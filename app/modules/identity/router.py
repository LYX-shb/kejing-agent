from typing import Annotated

from fastapi import APIRouter, Query, Request, Response

from app.modules.identity import repository, service
from app.modules.identity.dependencies import AdminDep, PrincipalDep, SessionDep
from app.modules.identity.schemas import AccountInput, AuditView, LoginResult, UserView

router = APIRouter(prefix="/api", tags=["identity"])


@router.post("/auth/login", response_model=LoginResult)
async def login(account: AccountInput, request: Request, session: SessionDep) -> LoginResult:
    return await service.login(
        session,
        account,
        request.app.state.settings.auth_session_ttl_seconds,
        request.app.state.dummy_password_hash,
        request.app.state.password_limiter,
    )


@router.get("/auth/me", response_model=UserView)
async def me(principal: PrincipalDep) -> UserView:
    return UserView(id=principal.user_id, username=principal.username, role=principal.role)


@router.post("/auth/logout", status_code=204)
async def logout(principal: PrincipalDep, session: SessionDep) -> Response:
    await service.logout(session, principal)
    return Response(status_code=204)


@router.get("/admin/audit-events", response_model=list[AuditView])
async def audit_events(
    principal: AdminDep,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
) -> list[AuditView]:
    events = await repository.list_audit(session, limit, offset)
    return [AuditView.model_validate(event) for event in events]
