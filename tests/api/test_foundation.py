import asyncio
import json
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.config import Settings, load_settings
from app.database import SchemaNotReady, event_loop_factory
from app.health import get_database
from app.main import create_app
from app.observability import request_id


def override_probe(app, effect=None):
    probe = AsyncMock()
    probe.probe.side_effect = effect
    app.dependency_overrides[get_database] = lambda: probe
    return probe


def test_live_never_uses_database(app, client):
    probe = override_probe(app, RuntimeError("database must not be called"))
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}
    probe.probe.assert_not_awaited()


def test_ready_success_and_request_correlation(app, client, log_output):
    probe = override_probe(app)
    response = client.get("/health/ready", headers={"X-Request-ID": "learn-module-00"})
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "database": "available",
        "reason": None,
        "request_id": "learn-module-00",
    }
    assert response.headers["X-Request-ID"] == "learn-module-00"
    assert response.headers["Cache-Control"] == "no-store"
    probe.probe.assert_awaited_once()
    records = [json.loads(line) for line in log_output.getvalue().splitlines()]
    access = next(item for item in records if item["event"] == "http_request")
    assert access["request_id"] == "learn-module-00"
    assert access["route"] == "/health/ready"


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (OperationalError("secret SQL", {}, Exception("private-password")), "database_unavailable"),
        (SchemaNotReady(), "schema_not_ready"),
    ],
)
def test_expected_dependency_failure_is_safe(app, client, log_output, failure, reason):
    override_probe(app, failure)
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["reason"] == reason
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    combined = response.text + log_output.getvalue()
    assert "private-password" not in combined
    assert "secret SQL" not in combined
    assert client.get("/health/live").status_code == 200


def test_slow_dependency_is_cancelled_within_budget(app, client):
    cancelled = []

    async def slow():
        try:
            await asyncio.sleep(5)
        finally:
            cancelled.append(True)

    override_probe(app, slow)
    start = time.perf_counter()
    response = client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["reason"] == "database_timeout"
    assert time.perf_counter() - start < 1
    assert cancelled == [True]


@pytest.mark.parametrize("incoming", [None, "x" * 65, "bad id", "含中文"])
def test_untrusted_request_id_is_replaced(client, incoming):
    # TestClient encodes headers as ASCII, so pass raw UTF-8 bytes for the non-ASCII case.
    headers = [] if incoming is None else [(b"X-Request-ID", incoming.encode())]
    response = client.get("/health/live", headers=headers)
    actual = response.headers["X-Request-ID"]
    assert len(actual) == 32
    int(actual, 16)
    assert actual != incoming


def test_duplicate_request_id_is_replaced(client):
    response = client.get(
        "/health/live", headers=[("X-Request-ID", "one"), ("X-Request-ID", "two")]
    )
    assert response.headers["X-Request-ID"] not in ("one", "two")


def test_request_context_is_isolated_across_concurrent_requests(app, client):
    @app.get("/test/context")
    async def context():
        before = request_id.get()
        await asyncio.sleep(0.02)
        return {"before": before, "after": request_id.get()}

    def fetch(identifier):
        return client.get("/test/context", headers={"X-Request-ID": identifier}).json()

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(fetch, ["parallel-a", "parallel-b"]))
    assert responses == [
        {"before": "parallel-a", "after": "parallel-a"},
        {"before": "parallel-b", "after": "parallel-b"},
    ]
    assert request_id.get() == "-"


def test_unexpected_error_is_safe_and_does_not_log_query(app, client, log_output):
    @app.get("/test/error")
    async def broken():
        raise RuntimeError("private-password postgres://private")

    response = client.get("/test/error?token=secret-query", headers={"X-Request-ID": "failure-1"})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert response.json()["request_id"] == response.headers["X-Request-ID"] == "failure-1"
    assert "private-password" not in response.text + log_output.getvalue()
    assert "secret-query" not in log_output.getvalue()
    assert '"exception_type": "RuntimeError"' in log_output.getvalue()
    assert "test_foundation.py:" in log_output.getvalue()


def test_404_and_validation_do_not_echo_user_input(app, client, log_output):
    @app.get("/test/number")
    async def number(value: int):
        return {"value": value}

    missing = client.get("/private-user-path")
    invalid = client.get("/test/number?value=private-input")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "http_404"
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "validation_error"
    assert "private-input" not in invalid.text + log_output.getvalue()
    assert "private-user-path" not in log_output.getvalue()


def test_unexpected_probe_bug_is_500_not_dependency_503(app, client):
    override_probe(app, ValueError("programming bug"))
    response = client.get("/health/ready")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"


def test_missing_config_fails_before_start(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", tmp_path / "absent.env")
    with pytest.raises(RuntimeError, match="Invalid configuration fields: database_url"):
        load_settings()
    assert "postgresql" not in capsys.readouterr().out


def test_invalid_config_does_not_disclose_input(monkeypatch, tmp_path):
    secret = "secret-invalid-password"
    monkeypatch.setenv("DATABASE_URL", secret)
    monkeypatch.setitem(Settings.model_config, "env_file", tmp_path / "absent.env")
    with pytest.raises(RuntimeError) as caught:
        create_app()
    assert secret not in str(caught.value)
    assert "database_url" in str(caught.value)


@pytest.mark.parametrize("timeout", [0, -1, 11])
def test_readiness_budget_must_be_bounded(settings, timeout):
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None, database_url=settings.database_url, readiness_timeout_seconds=timeout
        )


def test_engine_is_disposed_on_shutdown(settings, monkeypatch):
    from app.database import Database

    close = AsyncMock()
    monkeypatch.setattr(Database, "close", close)
    with TestClient(create_app(settings), backend_options={"loop_factory": event_loop_factory}):
        close.assert_not_awaited()
    close.assert_awaited_once()
