from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.service import Principal
from app.modules.publications import rule_service
from app.modules.publications.rule_models import RuleEvent, RulePointer, RuleVersion
from app.modules.publications.rule_schemas import RuleContentView, RuleVersionView


async def load_plan(
    session: AsyncSession,
    version_id: UUID,
    principal: Principal | None = None,
    *,
    preview: bool = False,
) -> RuleContentView:
    if preview and (principal is None or principal.role != "admin"):
        raise HTTPException(403)
    row = await session.get(RuleVersion, version_id)
    if row is None:
        raise HTTPException(404)
    if not preview:
        used = await session.scalar(
            select(RuleEvent.id).where(RuleEvent.rule_version_id == version_id).limit(1)
        )
        active = await session.scalar(
            select(RulePointer.scope_key).where(RulePointer.rule_version_id == version_id).limit(1)
        )
        if row.review_status != "approved" or (used is None and active is None):
            raise HTTPException(404)
    row, content = await rule_service.checked(session, version_id)
    return RuleContentView(version=RuleVersionView.model_validate(row), content=content)


async def list_plans(
    session: AsyncSession, principal: Principal | None = None, *, preview: bool = False
) -> list[dict]:
    if preview and (principal is None or principal.role != "admin"):
        raise HTTPException(403)
    query = select(RuleVersion)
    if not preview:
        query = query.join(RulePointer, RulePointer.rule_version_id == RuleVersion.id).where(
            RuleVersion.review_status == "approved"
        )
    else:
        # Limit draft catalog too. A version is selectable explicitly; no silent latest merge.
        query = query.where(
            or_(RuleVersion.review_status == "pending", RuleVersion.review_status == "approved")
        )
    rows = list(await session.scalars(query.order_by(RuleVersion.created_at.desc()).limit(100)))
    result = []
    for row in rows:
        loaded = await load_plan(session, row.id, principal, preview=preview)
        result.append(
            dict(
                rule_version_id=str(row.id),
                source_release_id=str(row.source_release_id),
                content_sha256=row.content_sha256,
                scope_key=row.scope_key,
                scope=loaded.content.scope.model_dump(),
                minimum_credits=str(loaded.content.minimum_credits),
                courses=len(loaded.content.courses),
                review_status=row.review_status,
                preview=preview,
                limitations=loaded.content.pending,
            )
        )
    return result
