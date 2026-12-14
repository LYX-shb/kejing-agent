from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

import anyio
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity import repository, security
from app.modules.identity.models import AuthSession, User
from app.modules.identity.schemas import AccountInput, LoginResult, UserView


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    username: str
    role: str
    session_id: UUID


async def provision_account(session: AsyncSession, account: AccountInput, role: str) -> User:
    """Local operator command only; never exposed as an HTTP registration endpoint."""
    if role not in {"member", "admin"}:
        raise ValueError("Unsupported account role")
    hashed = await anyio.to_thread.run_sync(
        security.hash_password, account.password.get_secret_value()
    )
    user = User(username=account.username, password_hash=hashed, role=role)
    session.add(user)
    try:
        await session.flush()
        repository.record_audit(
            session, actor_id=None, action="account.create", resource_id=user.id
        )
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ValueError("Account could not be created; username may already exist") from None
    return user


async def login(
    session: AsyncSession,
    account: AccountInput,
    ttl: int,
    dummy_hash: str,
    password_limiter: anyio.CapacityLimiter,
) -> LoginResult:
    user = await repository.find_user(session, account.username)
    hashed = user.password_hash if user else dummy_hash
    # Do not hold a pooled connection while waiting for password work in a thread.
    await session.rollback()
    # Password verification is CPU/memory intensive. Keep it outside the event loop.
    try:
        password_limiter.acquire_nowait()
    except anyio.WouldBlock:
        raise HTTPException(429, headers={"Retry-After": "1"}) from None
    try:
        matches = await anyio.to_thread.run_sync(
            security.verify_password, account.password.get_secret_value(), hashed
        )
    finally:
        password_limiter.release()
    user = await repository.find_user(session, account.username)
    if user is None or not user.is_active or user.password_hash != hashed or not matches:
        repository.record_audit(session, actor_id=None, action="auth.login", outcome="denied")
        await session.commit()
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    token = security.issue_token()
    expires_at = datetime.now(UTC) + timedelta(seconds=ttl)
    session.add(
        AuthSession(user_id=user.id, token_hash=security.token_digest(token), expires_at=expires_at)
    )
    repository.record_audit(session, actor_id=user.id, action="auth.login")
    await session.commit()
    return LoginResult(
        access_token=token, expires_at=expires_at, user=UserView.model_validate(user)
    )


async def logout(session: AsyncSession, principal: Principal) -> None:
    login_session = await session.get(AuthSession, principal.session_id)
    if login_session is None:
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    login_session.revoked_at = datetime.now(UTC)
    repository.record_audit(session, actor_id=principal.user_id, action="auth.logout")
    await session.commit()
