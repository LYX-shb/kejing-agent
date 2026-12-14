from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.config import Settings, load_settings
from app.database import Database
from app.health import router
from app.modules.conversations.router import router as conversations_router
from app.modules.identity.router import router as identity_router
from app.modules.identity.security import LoginAttemptMiddleware, hash_password
from app.modules.imports.router import router as imports_router
from app.modules.publications.router import router as publications_router
from app.modules.publications.rule_router import router as rule_versions_router
from app.observability import RequestContextMiddleware, configure_logging, error_response, logger


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else load_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database = Database(settings)
        try:
            app.state.database = database
            app.state.password_limiter = anyio.CapacityLimiter(2)
            app.state.import_upload_limiter = anyio.CapacityLimiter(2)
            app.state.dummy_password_hash = await anyio.to_thread.run_sync(
                hash_password, "dummy-only-secret"
            )
            logger.info("application_started")
            yield
        finally:
            await database.close()
            logger.info("application_stopped")

    app = FastAPI(
        title="课径 Kejing Agent API",
        version="0.3.2",
        lifespan=lifespan,
        debug=False,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.app_env != "production" else None,
    )
    app.state.settings = settings
    app.add_middleware(LoginAttemptMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(router)
    app.include_router(identity_router)
    app.include_router(conversations_router)
    app.include_router(imports_router)
    app.include_router(publications_router)
    app.include_router(rule_versions_router)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        response = error_response(exc.status_code, f"http_{exc.status_code}", "请求无法处理")
        if exc.status_code == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
        if exc.status_code == 429:
            response.headers["Retry-After"] = "1"
        return response

    @app.exception_handler(OperationalError)
    @app.exception_handler(PoolTimeoutError)
    async def database_error(request: Request, exc: Exception):
        logger.warning("database_request_failed", extra={"exception_type": type(exc).__name__})
        return error_response(503, "database_unavailable", "数据库暂时不可用，请稍后重试")

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return error_response(422, "validation_error", "请求参数不符合要求")

    return app
