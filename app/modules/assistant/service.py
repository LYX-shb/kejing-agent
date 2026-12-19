import copy
import time
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.modules.assistant.graph import run_agent
from app.modules.assistant.models import ChatRun
from app.modules.assistant.provider import ModelProvider
from app.modules.assistant.schemas import ChatInput
from app.modules.assistant.tools import ToolContext
from app.modules.catalog import access
from app.modules.conversations import service as conversations
from app.modules.conversations.models import Conversation
from app.modules.identity.repository import record_audit
from app.modules.identity.service import Principal
from app.modules.publications.models import SourceRelease
from app.modules.publications.service import digest_json
from app.modules.studies import service as studies
from app.observability import logger


def stored(run: ChatRun) -> dict:
    return dict(run_id=str(run.id), status=run.status, response=run.response)


async def get_owned(session: AsyncSession, owner: UUID, identifier: UUID) -> ChatRun:
    row = await session.scalar(
        select(ChatRun).where(ChatRun.id == identifier, ChatRun.owner_id == owner).with_for_update()
    )
    if row is None:
        raise HTTPException(404)
    now = await session.scalar(select(func.clock_timestamp()))
    if row.status == "running" and row.expires_at <= now:
        row.status = "failed"
        row.response = {"error": "execution_interrupted", "request_id": str(row.id)}
        row.completed_at = now
        record_audit(session, actor_id=owner, action="chat.interrupted", resource_id=row.id)
        await session.commit()
    return row


async def prepare(
    session: AsyncSession, data: ChatInput, principal: Principal | None
) -> ToolContext:
    keys = list(data.rule_version_ids)
    study = None
    if data.conversation_id:
        if principal is None:
            raise HTTPException(401)
        await conversations.get_owned(session, principal, data.conversation_id)
    if data.study_snapshot_id:
        if principal is None:
            raise HTTPException(401)
        record = await studies.owned(session, principal.user_id, data.study_snapshot_id)
        study = copy.deepcopy(record.result)
        if keys and keys != [record.rule_version_id]:
            raise HTTPException(409)
        if not keys:
            keys = [record.rule_version_id]
    if not keys:
        candidates = await access.list_plans(session, principal, preview=data.preview)
        matches = [
            p for p in candidates if p["scope"]["major"].replace("[软件]", "") in data.question
        ]
        names = [p["scope"]["major"] for p in matches]
        # A major name alone cannot choose between admission cohorts or versions.
        if len(names) == len(set(names)) and len(matches) <= 4:
            keys = [UUID(p["rule_version_id"]) for p in matches]
    plans = {}
    sources = {}
    for key in keys:
        plan = await access.load_plan(session, key, principal, preview=data.preview)
        source = await session.get(SourceRelease, plan.content.release_id)
        plans[str(key)] = plan
        sources[str(key)] = SimpleNamespace(
            id=source.id, manifest_sha256=source.manifest_sha256, units=copy.deepcopy(source.units)
        )
    return ToolContext(plans=plans, sources=sources, study=study)


async def answer(
    session: AsyncSession,
    settings: Settings,
    provider: ModelProvider,
    data: ChatInput,
    principal: Principal | None,
    key: str,
) -> dict:
    started = time.perf_counter()
    request = data.model_dump(mode="json")
    digest = digest_json(request)
    if principal:
        old = await session.scalar(
            select(ChatRun).where(
                ChatRun.owner_id == principal.user_id, ChatRun.idempotency_key == key
            )
        )
        if old:
            if old.request_sha256 != digest:
                raise HTTPException(409)
            old = await get_owned(session, principal.user_id, old.id)
            return stored(old)
    context = await prepare(session, data, principal)
    history = []
    if principal and data.conversation_id:
        previous = list(
            await session.scalars(
                select(ChatRun)
                .where(
                    ChatRun.owner_id == principal.user_id,
                    ChatRun.conversation_id == data.conversation_id,
                    ChatRun.status == "completed",
                )
                .order_by(ChatRun.created_at.desc())
                .limit(3)
            )
        )
        for run in reversed(previous):
            previous_versions = {
                item["rule_version_id"] for item in run.response.get("pinned_versions", [])
            }
            if (
                previous_versions != set(context.plans)
                or run.request.get("study_snapshot_id") != request.get("study_snapshot_id")
                or run.request.get("preview") != data.preview
            ):
                continue
            history.extend(
                [
                    {"role": "user", "content": run.request["question"]},
                    {"role": "assistant", "content": run.response["answer"]},
                ]
            )
    identifier = uuid4()
    if principal:
        now = await session.scalar(select(func.clock_timestamp()))
        inserted = await session.scalar(
            insert(ChatRun)
            .values(
                id=identifier,
                owner_id=principal.user_id,
                conversation_id=data.conversation_id,
                idempotency_key=key,
                request_sha256=digest,
                request=request,
                status="running",
                expires_at=now + timedelta(seconds=settings.agent_timeout_seconds + 30),
            )
            .on_conflict_do_nothing(index_elements=["owner_id", "idempotency_key"])
            .returning(ChatRun.id)
        )
        if inserted is None:
            await session.rollback()
            old = await session.scalar(
                select(ChatRun).where(
                    ChatRun.owner_id == principal.user_id, ChatRun.idempotency_key == key
                )
            )
            if old.request_sha256 != digest:
                raise HTTPException(409)
            return stored(await get_owned(session, principal.user_id, old.id))
        record_audit(
            session, actor_id=principal.user_id, action="chat.start", resource_id=identifier
        )
        await session.commit()
    else:
        await session.rollback()
    # All context has been copied before releasing the request's DB connection.
    try:
        output = await run_agent(settings, provider, context, data.question, history)
        response = dict(
            **output,
            run_id=str(identifier),
            question=data.question,
            citations=[context.evidence[i] for i in output["citation_ids"]],
            tool_trace=context.traces,
            artifacts=context.artifacts,
            preview=data.preview,
            study_snapshot_id=request.get("study_snapshot_id"),
            pinned_versions=[
                dict(
                    rule_version_id=k,
                    source_release_id=str(p.content.release_id),
                    content_sha256=p.version.content_sha256,
                    scope=p.content.scope.model_dump(),
                )
                for k, p in context.plans.items()
            ],
            duration_ms=round((time.perf_counter() - started) * 1000, 2),
        )
        if principal:
            run = await get_owned(session, principal.user_id, identifier)
            if run.status != "running":
                return stored(run)
            conversation_id = data.conversation_id
            if conversation_id is None:
                conversation_id = uuid4()
                session.add(
                    Conversation(
                        id=conversation_id, owner_id=principal.user_id, title=data.question[:120]
                    )
                )
                await session.flush()
            response["conversation_id"] = str(conversation_id)
            run.conversation_id = conversation_id
            run.response = response
            run.status = "completed"
            run.completed_at = await session.scalar(select(func.clock_timestamp()))
            record_audit(
                session, actor_id=principal.user_id, action="chat.complete", resource_id=run.id
            )
            await session.commit()
        logger.info(
            "chat_completed",
            extra={
                "mode": response["mode"],
                "model_steps": response["model_steps"],
                "usage_tokens": response["usage_tokens"],
                "tool_calls": len(context.traces),
            },
        )
        return dict(run_id=str(identifier), status="completed", response=response)
    except Exception:
        await session.rollback()
        if principal:
            run = await get_owned(session, principal.user_id, identifier)
            if run.status == "running":
                run.status = "failed"
                run.response = {"error": "execution_failed", "run_id": str(identifier)}
                run.completed_at = await session.scalar(select(func.clock_timestamp()))
                record_audit(
                    session, actor_id=principal.user_id, action="chat.failed", resource_id=run.id
                )
                await session.commit()
        raise
