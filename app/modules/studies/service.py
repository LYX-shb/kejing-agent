from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.catalog.access import load_plan
from app.modules.identity.repository import record_audit
from app.modules.identity.service import Principal
from app.modules.publications.service import digest_json
from app.modules.studies.calculator import calculate
from app.modules.studies.models import StudySnapshot
from app.modules.studies.schemas import StudyInput


async def create(
    session: AsyncSession, principal: Principal, data: StudyInput, key: str
) -> StudySnapshot:
    payload = data.model_dump(mode="json")
    digest = digest_json(payload)
    plan = await load_plan(session, data.rule_version_id, principal, preview=data.preview)
    result = calculate(plan.content, data)
    inserted = await session.scalar(
        insert(StudySnapshot)
        .values(
            id=uuid4(),
            owner_id=principal.user_id,
            rule_version_id=data.rule_version_id,
            idempotency_key=key,
            request_sha256=digest,
            payload=payload,
            result=result,
        )
        .on_conflict_do_nothing(index_elements=["owner_id", "idempotency_key"])
        .returning(StudySnapshot.id)
    )
    row = await session.scalar(
        select(StudySnapshot).where(
            StudySnapshot.owner_id == principal.user_id, StudySnapshot.idempotency_key == key
        )
    )
    if row.request_sha256 != digest:
        raise HTTPException(409)
    # A replay returns the already frozen result, independent of current rule pointers.
    # Write audit once, alongside the first snapshot.
    if inserted is not None:
        record_audit(
            session, actor_id=principal.user_id, action="study.snapshot", resource_id=row.id
        )
    await session.commit()
    return row


async def owned(session: AsyncSession, user_id: UUID, identifier: UUID) -> StudySnapshot:
    row = await session.scalar(
        select(StudySnapshot).where(
            StudySnapshot.id == identifier, StudySnapshot.owner_id == user_id
        )
    )
    if row is None:
        raise HTTPException(404)
    return row
