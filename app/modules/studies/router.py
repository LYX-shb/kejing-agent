from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header, Query
from sqlalchemy import select

from app.modules.identity.dependencies import PrincipalDep, SessionDep
from app.modules.studies import service
from app.modules.studies.models import StudySnapshot
from app.modules.studies.schemas import StudyInput

router = APIRouter(prefix="/api/studies", tags=["personal study snapshots"])


def view(row: StudySnapshot, *, detail: bool = False) -> dict:
    result = dict(
        id=str(row.id),
        rule_version_id=str(row.rule_version_id),
        created_at=row.created_at.isoformat(),
        input_rows=len(row.payload["records"]),
    )
    if detail:
        result.update(records=row.payload["records"], result=row.result)
    return result


@router.post("", status_code=201)
async def create(
    data: StudyInput,
    principal: PrincipalDep,
    session: SessionDep,
    idempotency_key: Annotated[str, Header(pattern=r"^[A-Za-z0-9._:-]{8,64}$")],
) -> dict:
    return view(await service.create(session, principal, data, idempotency_key), detail=True)


@router.get("")
async def listing(
    principal: PrincipalDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[dict]:
    rows = await session.scalars(
        select(StudySnapshot)
        .where(StudySnapshot.owner_id == principal.user_id)
        .order_by(StudySnapshot.created_at.desc(), StudySnapshot.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [view(row) for row in rows]


@router.get("/{identifier}")
async def detail(identifier: UUID, principal: PrincipalDep, session: SessionDep) -> dict:
    return view(await service.owned(session, principal.user_id, identifier), detail=True)
