from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.identity import repository, security
from app.modules.identity.service import Principal

bearer = HTTPBearer(auto_error=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    # A session belongs to one request. Services explicitly commit writes.
    async with request.app.state.database.sessions() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def current_principal(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    if credentials is None or not security.TOKEN_PATTERN.fullmatch(credentials.credentials):
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    authenticated = await repository.find_authenticated(
        session, security.token_digest(credentials.credentials)
    )
    if authenticated is None:
        raise HTTPException(401, headers={"WWW-Authenticate": "Bearer"})
    user, login_session = authenticated
    return Principal(user.id, user.username, user.role, login_session.id)


PrincipalDep = Annotated[Principal, Depends(current_principal)]


async def optional_principal(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal | None:
    if credentials is None:
        return None
    return await current_principal(session, credentials)


OptionalPrincipalDep = Annotated[Principal | None, Depends(optional_principal)]


async def require_admin(principal: PrincipalDep, session: SessionDep) -> Principal:
    if principal.role != "admin":
        repository.record_audit(
            session, actor_id=principal.user_id, action="admin.audit.read", outcome="denied"
        )
        await session.commit()
        raise HTTPException(403)
    return principal


AdminDep = Annotated[Principal, Depends(require_admin)]
