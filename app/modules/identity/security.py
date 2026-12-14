import hashlib
import re
import secrets
import time

from pwdlib import PasswordHash
from starlette.types import ASGIApp, Receive, Scope, Send

from app.observability import error_response

password_hasher = PasswordHash.recommended()
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43}\Z")


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hasher.verify(password, hashed)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def issue_token() -> str:
    return secrets.token_urlsafe(32)


class LoginLimiter:
    """Single-process source limiter; trusts the socket peer, not forwarded client headers."""

    def __init__(self, limit: int = 10, window: float = 60, max_keys: int = 4096) -> None:
        self.limit = limit
        self.window = window
        self.max_keys = max_keys
        self.entries: dict[str, tuple[float, int]] = {}

    def allow(self, source: str) -> bool:
        now = time.monotonic()
        start, count = self.entries.get(source, (now, 0))
        if now - start >= self.window:
            start, count = now, 0
        if source not in self.entries and len(self.entries) >= self.max_keys:
            self.entries = {
                key: value for key, value in self.entries.items() if now - value[0] < self.window
            }
            if len(self.entries) >= self.max_keys:
                return False
        if count >= self.limit:
            return False
        self.entries[source] = (start, count + 1)
        return True


class LoginAttemptMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.limiter = LoginLimiter()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"].rstrip("/") == "/api/auth/login"
        ):
            source = scope["client"][0] if scope.get("client") else "unknown"
            if not self.limiter.allow(source):
                response = error_response(429, "login_rate_limited", "登录请求过于频繁，请稍后重试")
                response.headers["Retry-After"] = "60"
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
