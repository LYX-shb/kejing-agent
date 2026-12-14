from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity.models import AuditEvent, AuthSession, User
from app.observability import request_id


async def find_user(session: AsyncSession, username: str) -> User | None:
    return await session.scalar(select(User).where(User.username == username))


async def find_authenticated(
    session: AsyncSession, token_hash: str
) -> tuple[User, AuthSession] | None:
    result = await session.execute(
        select(User, AuthSession)
        .join(AuthSession, AuthSession.user_id == User.id)
        .where(
            AuthSession.token_hash == token_hash,
            AuthSession.expires_at > datetime.now(UTC),
            AuthSession.revoked_at.is_(None),
            User.is_active.is_(True),
        )
    )
    row = result.one_or_none()
    return (row[0], row[1]) if row else None


def record_audit(
    session: AsyncSession,
    *,
    actor_id: UUID | None,
    action: str,
    outcome: str = "success",
    resource_id: UUID | None = None,
) -> None:
    session.add(
        AuditEvent(
            actor_id=actor_id,
            action=action,
            outcome=outcome,
            resource_id=resource_id,
            request_id=request_id.get(),
        )
    )


async def list_audit(session: AsyncSession, limit: int, offset: int) -> list[AuditEvent]:
    result = await session.scalars(
        select(AuditEvent)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(result)
