from typing import Annotated
from uuid import UUID

import anyio
from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import ValidationError
from sqlalchemy import select
from starlette.requests import ClientDisconnect

from app.modules.identity.dependencies import AdminDep, SessionDep
from app.modules.imports import service
from app.modules.imports.models import ImportJob, ImportResult
from app.modules.imports.schemas import FileKind, JobView, PlanScope, PreviewView
from app.modules.imports.storage import MAX_FILE_BYTES, save_source

router = APIRouter(prefix="/api/admin/imports", tags=["document imports"])


@router.post("", status_code=202, response_model=JobView)
async def submit(
    request: Request,
    principal: AdminDep,
    session: SessionDep,
    file_kind: FileKind,
    scope: Annotated[str, Query(max_length=2048)],
    idempotency_key: Annotated[str, Header(pattern=r"^[A-Za-z0-9._:-]{8,64}$")],
) -> JobView:
    try:
        plan_scope = PlanScope.model_validate_json(scope)
    except ValidationError:
        raise HTTPException(422) from None
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/octet-stream":
        raise HTTPException(415)
    # Authentication is complete before streaming the raw body; release its DB connection.
    await session.rollback()
    limiter = request.app.state.import_upload_limiter
    try:
        limiter.acquire_nowait()
    except anyio.WouldBlock:
        raise HTTPException(429, headers={"Retry-After": "1"}) from None
    try:
        data = bytearray()
        try:
            with anyio.fail_after(15):
                async for chunk in request.stream():
                    if len(data) + len(chunk) > MAX_FILE_BYTES:
                        raise HTTPException(413)
                    data.extend(chunk)
        except (TimeoutError, ClientDisconnect):
            raise HTTPException(408) from None
        if not data:
            raise HTTPException(422)
        try:
            digest = await anyio.to_thread.run_sync(
                save_source, request.app.state.settings.import_storage_dir, bytes(data)
            )
        except OSError:
            raise HTTPException(503) from None
        job = await service.submit(
            session, principal, plan_scope, file_kind, digest, len(data), idempotency_key
        )
        return JobView.model_validate(job)
    finally:
        limiter.release()


@router.get("", response_model=list[JobView])
async def list_jobs(
    principal: AdminDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[JobView]:
    jobs = await session.scalars(
        select(ImportJob)
        .order_by(ImportJob.created_at.desc(), ImportJob.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [JobView.model_validate(job) for job in jobs]


@router.get("/{job_id}", response_model=JobView)
async def get_job(job_id: UUID, principal: AdminDep, session: SessionDep) -> JobView:
    return JobView.model_validate(await service.get_job(session, job_id))


@router.get("/{job_id}/preview", response_model=PreviewView)
async def preview(
    job_id: UUID,
    principal: AdminDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> PreviewView:
    job = await service.get_job(session, job_id)
    if job.status != "succeeded":
        raise HTTPException(409)
    result = await session.get(ImportResult, job_id)
    if result is None:
        raise RuntimeError("Extraction result missing for completed task")
    return PreviewView(
        job_id=job_id,
        parser_revision=result.parser_revision,
        character_count=result.character_count,
        total_units=len(result.units),
        units=result.units[offset : offset + limit],
    )


@router.post("/{job_id}/retry", response_model=JobView)
async def retry(job_id: UUID, principal: AdminDep, session: SessionDep) -> JobView:
    return JobView.model_validate(await service.retry(session, principal, job_id))
