from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select

from app.modules.identity.dependencies import AdminDep, SessionDep
from app.modules.publications import rule_service
from app.modules.publications.router import ScopeKey
from app.modules.publications.rule_models import RulePointer, RuleVersion
from app.modules.publications.rule_schemas import (
    RuleBuildInput,
    RuleContentView,
    RulePointerView,
    RuleReviewInput,
    RuleSwitchInput,
    RuleVersionView,
)

router = APIRouter(prefix="/api/admin/rule-versions", tags=["rule versions"])


@router.post("", status_code=201, response_model=RuleVersionView)
async def build(data: RuleBuildInput, principal: AdminDep, session: SessionDep) -> RuleVersionView:
    return RuleVersionView.model_validate(
        await rule_service.build(session, principal, data.source_release_id)
    )


@router.get("/scopes/{scope_key}", response_model=RulePointerView)
async def current(scope_key: ScopeKey, principal: AdminDep, session: SessionDep) -> RulePointerView:
    pointer = await session.get(RulePointer, scope_key)
    if pointer is None:
        raise HTTPException(404)
    return RulePointerView.model_validate(pointer)


@router.get("/scopes/{scope_key}/versions", response_model=list[RuleVersionView])
async def versions(
    scope_key: ScopeKey,
    principal: AdminDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[RuleVersionView]:
    rows = await session.scalars(
        select(RuleVersion)
        .where(RuleVersion.scope_key == scope_key)
        .order_by(RuleVersion.created_at.desc(), RuleVersion.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [RuleVersionView.model_validate(row) for row in rows]


@router.post("/scopes/{scope_key}/activate", response_model=RulePointerView)
async def activate(
    scope_key: ScopeKey, data: RuleSwitchInput, principal: AdminDep, session: SessionDep
) -> RulePointerView:
    return RulePointerView.model_validate(
        await rule_service.switch(session, principal, scope_key, data, rollback=False)
    )


@router.post("/scopes/{scope_key}/rollback", response_model=RulePointerView)
async def rollback(
    scope_key: ScopeKey, data: RuleSwitchInput, principal: AdminDep, session: SessionDep
) -> RulePointerView:
    return RulePointerView.model_validate(
        await rule_service.switch(session, principal, scope_key, data, rollback=True)
    )


@router.get("/{version_id}", response_model=RuleVersionView)
async def detail(version_id: UUID, principal: AdminDep, session: SessionDep) -> RuleVersionView:
    row, _ = await rule_service.checked(session, version_id)
    return RuleVersionView.model_validate(row)


@router.get("/{version_id}/content", response_model=RuleContentView)
async def content(version_id: UUID, principal: AdminDep, session: SessionDep) -> RuleContentView:
    row, view = await rule_service.checked(session, version_id)
    return RuleContentView(version=RuleVersionView.model_validate(row), content=view)


@router.post("/{version_id}/review", response_model=RuleVersionView)
async def review(
    version_id: UUID, data: RuleReviewInput, principal: AdminDep, session: SessionDep
) -> RuleVersionView:
    return RuleVersionView.model_validate(
        await rule_service.review(session, principal, version_id, data)
    )
