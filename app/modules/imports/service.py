import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.repository import record_audit
from app.modules.identity.service import Principal
from app.modules.imports.models import ImportJob, ImportReceipt
from app.modules.imports.parser import parser_revision
from app.modules.imports.schemas import PlanScope


async def submit(
    session: AsyncSession,
    principal: Principal,
    scope: PlanScope,
    file_kind: str,
    digest: str,
    byte_count: int,
    idempotency_key: str,
) -> ImportJob:
    payload = {
        "schema": 1,
        "parser": parser_revision(file_kind),
        "scope": scope.model_dump(),
        "kind": file_kind,
        "sha256": digest,
    }
    fingerprint = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    job_id = uuid4()
    await session.execute(
        insert(ImportJob)
        .values(
            id=job_id,
            fingerprint=fingerprint,
            file_sha256=digest,
            file_kind=file_kind,
            byte_count=byte_count,
            scope=scope.model_dump(),
            created_by=principal.user_id,
        )
        .on_conflict_do_nothing(index_elements=["fingerprint"])
    )
    job = await session.scalar(select(ImportJob).where(ImportJob.fingerprint == fingerprint))
    assert job is not None
    await session.execute(
        insert(ImportReceipt)
        .values(
            id=uuid4(),
            actor_id=principal.user_id,
            idempotency_key=idempotency_key,
            fingerprint=fingerprint,
            job_id=job.id,
        )
        .on_conflict_do_nothing(index_elements=["actor_id", "idempotency_key"])
    )
    receipt = await session.scalar(
        select(ImportReceipt).where(
            ImportReceipt.actor_id == principal.user_id,
            ImportReceipt.idempotency_key == idempotency_key,
        )
    )
    if receipt is None or receipt.fingerprint != fingerprint:
        await session.rollback()
        raise HTTPException(409)
    record_audit(session, actor_id=principal.user_id, action="import.submit", resource_id=job.id)
    await session.commit()
    return job


async def get_job(session: AsyncSession, job_id: UUID) -> ImportJob:
    job = await session.get(ImportJob, job_id)
    if job is None:
        raise HTTPException(404)
    return job


async def retry(session: AsyncSession, principal: Principal, job_id: UUID) -> ImportJob:
    job = await session.scalar(
        update(ImportJob)
        .where(ImportJob.id == job_id, ImportJob.status == "failed", ImportJob.attempts < 3)
        .values(status="queued", error_code=None)
        .returning(ImportJob)
    )
    if job is None:
        await get_job(session, job_id)
        raise HTTPException(409)
    record_audit(session, actor_id=principal.user_id, action="import.retry", resource_id=job_id)
    await session.commit()
    return job
