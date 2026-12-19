from typing import Annotated
from uuid import UUID, uuid4

import anyio
from fastapi import APIRouter, Header, HTTPException, Request
from sqlalchemy import select

from app.modules.assistant import service
from app.modules.assistant.models import ChatRun
from app.modules.assistant.schemas import ChatInput
from app.modules.conversations import service as conversations
from app.modules.identity.dependencies import OptionalPrincipalDep, PrincipalDep, SessionDep

router = APIRouter(prefix="/api/chat", tags=["assistant"])


@router.get("/status")
async def status(request: Request) -> dict:
    settings = request.app.state.settings
    return dict(
        model_configured=settings.llm_available,
        model=settings.llm_model if settings.llm_available else None,
        mode="agent" if settings.llm_available else "evidence_only",
        max_steps=settings.agent_max_steps,
        max_tools=settings.agent_max_tools,
        token_budget=settings.agent_token_budget,
    )


@router.post("")
async def answer(
    data: ChatInput,
    request: Request,
    session: SessionDep,
    principal: OptionalPrincipalDep,
    idempotency_key: Annotated[str | None, Header(pattern=r"^[A-Za-z0-9._:-]{8,64}$")] = None,
) -> dict:
    limiter = request.app.state.agent_limiter
    if principal is not None and idempotency_key is None:
        raise HTTPException(422)
    try:
        limiter.acquire_nowait()
    except anyio.WouldBlock:
        raise HTTPException(429, headers={"Retry-After": "1"}) from None
    try:
        return await service.answer(
            session,
            request.app.state.settings,
            request.app.state.model_provider,
            data,
            principal,
            idempotency_key or uuid4().hex,
        )
    finally:
        limiter.release()


@router.get("/runs/{identifier}")
async def run(identifier: UUID, principal: PrincipalDep, session: SessionDep) -> dict:
    return service.stored(await service.get_owned(session, principal.user_id, identifier))


@router.get("/conversations/{identifier}")
async def history(identifier: UUID, principal: PrincipalDep, session: SessionDep) -> list[dict]:
    await conversations.get_owned(session, principal, identifier)
    rows = await session.scalars(
        select(ChatRun)
        .where(
            ChatRun.owner_id == principal.user_id,
            ChatRun.conversation_id == identifier,
            ChatRun.status == "completed",
        )
        .order_by(ChatRun.created_at.desc(), ChatRun.id.desc())
        .limit(100)
    )
    return [service.stored(row) for row in reversed(list(rows))]
