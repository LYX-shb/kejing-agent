from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import anyio
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.exceptions import HTTPException

from app.config import Settings, load_settings
from app.database import Database
from app.health import router
from app.metrics import HttpMetrics
from app.metrics import router as metrics_router
from app.modules.assistant.provider import ModelProvider
from app.modules.assistant.router import router as assistant_router
from app.modules.catalog.router import router as catalog_router
from app.modules.conversations.router import router as conversations_router
from app.modules.identity.router import router as identity_router
from app.modules.identity.security import LoginAttemptMiddleware, hash_password
from app.modules.imports.router import router as imports_router
from app.modules.publications.router import router as publications_router
from app.modules.publications.rule_router import router as rule_versions_router
from app.modules.studies.router import router as studies_router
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
            app.state.agent_limiter = anyio.CapacityLimiter(2)
            app.state.model_provider = ModelProvider(settings)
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
        version="0.5.0",
        lifespan=lifespan,
        debug=False,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.app_env != "production" else None,
    )
    app.state.settings = settings
    app.state.http_metrics = HttpMetrics()
    app.add_middleware(LoginAttemptMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(router)
    app.include_router(identity_router)
    app.include_router(conversations_router)
    app.include_router(imports_router)
    app.include_router(publications_router)
    app.include_router(rule_versions_router)
    app.include_router(catalog_router)
    app.include_router(studies_router)
    app.include_router(assistant_router)
    app.include_router(metrics_router)

    @app.get("/", include_in_schema=False)
    async def frontend():
        index = settings.frontend_dir / "index.html"
        if not index.is_file():
            return error_response(404, "ui_not_built", "请先构建前端，再启动应用")
        return FileResponse(index)

    assets = settings.frontend_dir / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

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
