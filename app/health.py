import asyncio
from typing import Annotated, Literal, Protocol

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import JSONResponse

from app.database import SchemaNotReady
from app.observability import logger, request_id

router = APIRouter(prefix="/health", tags=["health"])


class DatabaseProbe(Protocol):
    async def probe(self) -> None: ...


class LiveResponse(BaseModel):
    status: Literal["alive"] = "alive"


class ReadyResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    database: Literal["available", "unavailable"]
    reason: Literal["database_unavailable", "database_timeout", "schema_not_ready"] | None = None
    request_id: str


def get_database(request: Request) -> DatabaseProbe:
    return request.app.state.database


@router.get("/live", response_model=LiveResponse)
async def live() -> LiveResponse:
    return LiveResponse()


@router.get("/ready", response_model=ReadyResponse, responses={503: {"model": ReadyResponse}})
async def ready(
    request: Request, database: Annotated[DatabaseProbe, Depends(get_database)]
) -> ReadyResponse | JSONResponse:
    reason = None
    try:
        # Covers pool acquisition, connect, pre-ping and SQL, not just the final query.
        async with asyncio.timeout(request.app.state.settings.readiness_timeout_seconds):
            await database.probe()
    except TimeoutError:
        reason = "database_timeout"
    except SchemaNotReady:
        reason = "schema_not_ready"
    except SQLAlchemyError:
        reason = "database_unavailable"

    payload = ReadyResponse(
        status="not_ready" if reason else "ready",
        database="unavailable" if reason else "available",
        reason=reason,
        request_id=request_id.get(),
    )
    if reason:
        logger.warning("readiness_failed", extra={"reason": reason})
        return JSONResponse(status_code=503, content=payload.model_dump())
    return payload
