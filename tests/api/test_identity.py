import time
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.database import event_loop_factory
from app.modules.identity.dependencies import current_principal
from app.modules.identity.security import LoginLimiter, hash_password, token_digest, verify_password
from app.modules.identity.service import Principal


@pytest.mark.parametrize("path", ["/api/auth/me", "/api/conversations", "/api/admin/audit-events"])
def test_missing_credentials_are_401(client, path):
    response = client.get(path)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["request_id"] == response.headers["X-Request-ID"]


def test_invalid_token_is_rejected_without_database(client):
    response = client.get("/api/auth/me", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401
    assert "invalid" not in response.text


def test_login_extra_role_and_oversized_password_are_rejected(client):
    response = client.post(
        "/api/auth/login",
        json={
            "username": "member",
            "password": "test-password-only",
            "role": "admin",
        },
    )
    assert response.status_code == 422
    assert "test-password-only" not in response.text
    response = client.post("/api/auth/login", json={"username": "member", "password": "x" * 129})
    assert response.status_code == 422


def test_login_limit_precedes_database_and_validation(client):
    for _ in range(10):
        assert client.post("/api/auth/login", json={}).status_code == 422
    response = client.post("/api/auth/login", json={})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert client.get("/health/live").status_code == 200


def test_limiter_recovers_and_bounds_key_count(monkeypatch):
    current = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: current[0])
    limiter = LoginLimiter(limit=1, window=10, max_keys=1)
    assert limiter.allow("source-a")
    assert not limiter.allow("source-a")
    assert not limiter.allow("source-b")
    current[0] = 111
    assert limiter.allow("source-b")
    assert len(limiter.entries) == 1


def test_password_hash_is_salted_and_verifies():
    password = "unit-test-password-123"
    first, second = hash_password(password), hash_password(password)
    assert first != second
    assert first.startswith("$argon2id$")
    assert verify_password(password, first)
    assert not verify_password("incorrect-test-password", first)
    assert password not in first
    assert len(token_digest("x" * 43)) == 64


def test_body_cannot_override_owner(app, client):
    app.dependency_overrides[current_principal] = lambda: Principal(
        uuid4(), "member", "member", uuid4()
    )
    response = client.post("/api/conversations", json={"title": "x", "owner_id": str(uuid4())})
    assert response.status_code == 422


def test_current_principal_database_failure_is_safe(app, client, monkeypatch):
    from app.modules.identity import repository

    monkeypatch.setattr(
        repository,
        "find_authenticated",
        AsyncMock(side_effect=OperationalError("private-sql", {}, Exception("private-password"))),
    )
    response = client.get("/api/auth/me", headers={"Authorization": "Bearer " + "a" * 43})
    assert response.status_code == 503
    assert "private-password" not in response.text
    assert "private-sql" not in response.text


def test_identity_dependency_does_not_accept_cookie_or_user_header(client):
    response = client.get(
        "/api/auth/me",
        headers={
            "X-User-ID": str(uuid4()),
            "X-Role": "admin",
            "Cookie": "access_token=made-up-token",
        },
    )
    assert response.status_code == 401


def test_owner_dependency_programming_error_remains_500(app, client):
    async def broken():
        raise RuntimeError("private-error-detail")

    app.dependency_overrides[current_principal] = broken
    response = client.get("/api/conversations")
    assert response.status_code == 500
    assert "private-error-detail" not in response.text


def test_database_closes_when_startup_preparation_fails(settings, monkeypatch):
    from app import main

    database = main.Database(settings)
    database.close = AsyncMock()

    def fail_hash(password):
        raise RuntimeError("private startup detail")

    monkeypatch.setattr(main, "Database", lambda current_settings: database)
    monkeypatch.setattr(main, "hash_password", fail_hash)
    app = main.create_app(settings)

    with pytest.raises(RuntimeError, match="private startup detail"):
        with TestClient(app, backend_options={"loop_factory": event_loop_factory}):
            pass

    database.close.assert_awaited_once_with()
