from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from app.modules.catalog import access, comparison, search
from app.modules.identity.dependencies import OptionalPrincipalDep, SessionDep
from app.modules.publications.models import SourceRelease
from app.modules.publications.rule_schemas import RuleContentView

router = APIRouter(prefix="/api/plans", tags=["published plans"])


class CompareInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_version_ids: list[UUID] = Field(min_length=2, max_length=4)
    preview: bool = False


@router.get("")
async def catalog(
    session: SessionDep, principal: OptionalPrincipalDep, preview: bool = False
) -> list:
    return await access.list_plans(session, principal, preview=preview)


@router.post("/compare")
async def compare(data: CompareInput, session: SessionDep, principal: OptionalPrincipalDep) -> dict:
    from fastapi import HTTPException

    if len(set(data.rule_version_ids)) != len(data.rule_version_ids):
        raise HTTPException(422)
    plans = [
        await access.load_plan(session, i, principal, preview=data.preview)
        for i in data.rule_version_ids
    ]
    return comparison.compare_plans(plans)


@router.get("/{version_id}", response_model=RuleContentView)
async def detail(
    version_id: UUID, session: SessionDep, principal: OptionalPrincipalDep, preview: bool = False
) -> RuleContentView:
    return await access.load_plan(session, version_id, principal, preview=preview)


@router.get("/{version_id}/search")
async def evidence(
    version_id: UUID,
    session: SessionDep,
    principal: OptionalPrincipalDep,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    top_k: Annotated[int, Query(ge=1, le=10)] = 5,
    preview: bool = False,
) -> dict:
    plan = await access.load_plan(session, version_id, principal, preview=preview)
    source = await session.get(SourceRelease, plan.content.release_id)
    return dict(
        rule_version_id=str(version_id),
        source_release_id=str(source.id),
        query=q,
        method="bm25_character_bigrams",
        evidence=search.search(source, q, top_k),
        semantic_embeddings=False,
    )
