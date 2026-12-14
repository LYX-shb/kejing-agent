import json
import logging
import re
import sys
import time
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id: ContextVar[str] = ContextVar("request_id", default="-")
logger = logging.getLogger("academic_agent")
REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
            "request_id": request_id.get(),
        }
        for key in (
            "method",
            "route",
            "status_code",
            "duration_ms",
            "reason",
            "exception_type",
            "error_site",
            "mode",
            "model_steps",
            "usage_tokens",
            "tool_calls",
        ):
            if hasattr(record, key):
                payload[key] = getattr(record, key)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    # Only configure our logger. Do not overwrite the host/test runner's root handlers.
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonFormatter())
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}, "request_id": request_id.get()},
    )


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = [
            v.decode("latin-1") for k, v in scope["headers"] if k.lower() == b"x-request-id"
        ]
        chosen = (
            incoming[0]
            if len(incoming) == 1 and REQUEST_ID_PATTERN.fullmatch(incoming[0])
            else uuid4().hex
        )
        token = request_id.set(chosen)
        started = time.perf_counter()
        status = 500
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = chosen
                headers["Cache-Control"] = "no-store"
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                if scope.get("path") != "/docs":
                    headers["Content-Security-Policy"] = (
                        "default-src 'self'; script-src 'self'; style-src 'self'; "
                        "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
                        "frame-ancestors 'none'; base-uri 'self'; "
                        "form-action 'self'; object-src 'none'"
                    )
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_with_id)
            except Exception as exc:
                frames = list(traceback.walk_tb(exc.__traceback__))
                frame, line = frames[-1]
                site = f"{Path(frame.f_code.co_filename).name}:{line}:{frame.f_code.co_name}"
                logger.error(
                    "request_failed",
                    extra={"exception_type": type(exc).__name__, "error_site": site},
                )
                if response_started:
                    raise RuntimeError("Response stream failed") from None
                await error_response(500, "internal_error", "服务暂时发生错误")(
                    scope, receive, send_with_id
                )
        finally:
            route = getattr(scope.get("route"), "path", "<unmatched>")
            duration_ms = (time.perf_counter() - started) * 1000
            metrics = getattr(getattr(scope.get("app"), "state", None), "http_metrics", None)
            if metrics is not None:
                metrics.observe(scope["method"], route, status, duration_ms)
            logger.info(
                "http_request",
                extra={
                    "method": scope["method"],
                    "route": route,
                    "status_code": status,
                    "duration_ms": round(duration_ms, 2),
                },
            )
            request_id.reset(token)
