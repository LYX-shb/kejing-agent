from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Path, Query
from sqlalchemy import select

from app.modules.identity.dependencies import AdminDep, SessionDep
from app.modules.publications import service
from app.modules.publications.models import PublicationPointer, SourceRelease
from app.modules.publications.rules import RulesView, build_rules
from app.modules.publications.schemas import (
    CandidateInput,
    PlanReviewView,
    PointerView,
    ReleasePreview,
    ReleaseView,
    ReviewInput,
    SwitchInput,
)

router = APIRouter(prefix="/api/admin/source-releases", tags=["source publication"])
ScopeKey = Annotated[str, Path(pattern=r"^[a-f0-9]{64}$")]


@router.post("", status_code=201, response_model=ReleaseView)
async def candidate(data: CandidateInput, principal: AdminDep, session: SessionDep) -> ReleaseView:
    return ReleaseView.model_validate(
        await service.create_candidate(session, principal, data.import_job_id)
    )


@router.get("/scopes/{scope_key}", response_model=PointerView)
async def current(scope_key: ScopeKey, principal: AdminDep, session: SessionDep) -> PointerView:
    pointer = await session.get(PublicationPointer, scope_key)
    if pointer is None:
        raise HTTPException(404)
    return PointerView.model_validate(pointer)


@router.post("/scopes/{scope_key}/publish", response_model=PointerView)
async def publish(
    scope_key: ScopeKey, data: SwitchInput, principal: AdminDep, session: SessionDep
) -> PointerView:
    return PointerView.model_validate(
        await service.switch(session, principal, scope_key, data, rollback=False)
    )


@router.get("/scopes/{scope_key}/versions", response_model=list[ReleaseView])
async def versions(
    scope_key: ScopeKey,
    principal: AdminDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[ReleaseView]:
    releases = await session.scalars(
        select(SourceRelease)
        .where(SourceRelease.scope_key == scope_key)
        .order_by(SourceRelease.created_at.desc(), SourceRelease.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [ReleaseView.model_validate(release) for release in releases]


@router.post("/scopes/{scope_key}/rollback", response_model=PointerView)
async def rollback(
    scope_key: ScopeKey, data: SwitchInput, principal: AdminDep, session: SessionDep
) -> PointerView:
    return PointerView.model_validate(
        await service.switch(session, principal, scope_key, data, rollback=True)
    )


@router.get("/{release_id}", response_model=ReleaseView)
async def detail(release_id: UUID, principal: AdminDep, session: SessionDep) -> ReleaseView:
    return ReleaseView.model_validate(await service.get_release(session, release_id))


@router.post("/{release_id}/review", response_model=ReleaseView)
async def review(
    release_id: UUID, data: ReviewInput, principal: AdminDep, session: SessionDep
) -> ReleaseView:
    return ReleaseView.model_validate(await service.review(session, principal, release_id, data))


@router.get("/{release_id}/preview", response_model=ReleasePreview)
async def preview(
    release_id: UUID,
    principal: AdminDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=20)] = 10,
    offset: Annotated[int, Query(ge=0, le=100000)] = 0,
) -> ReleasePreview:
    release = await service.get_release(session, release_id)
    return ReleasePreview(
        release_id=release.id,
        manifest_sha256=release.manifest_sha256,
        source_import_id=release.import_job_id,
        parser_revision=release.parser_revision,
        total_units=len(release.units),
        units=release.units[offset : offset + limit],
    )


@router.get("/{release_id}/plan-review")
async def plan_review(release_id: UUID, principal: AdminDep, session: SessionDep) -> PlanReviewView:
    return await service.inspect_plan(session, release_id)


@router.get("/{release_id}/plan-rules", response_model=RulesView)
async def plan_rules(release_id: UUID, principal: AdminDep, session: SessionDep) -> RulesView:
    source = await service.inspect_plan(session, release_id)
    return build_rules(source.release_id, source.manifest_sha256, source.scope, source.review)
