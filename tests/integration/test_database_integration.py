"""Real PostgreSQL only; mutations are confined to an explicitly named dedicated test database."""

import asyncio
import time

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.config import Settings
from app.database import event_loop_factory
from app.main import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def real_app(database_url, migrated_database):
    settings = Settings(_env_file=None, database_url=database_url, readiness_timeout_seconds=1)
    return create_app(settings)


@pytest.fixture
def real_client(real_app):
    with TestClient(real_app, backend_options={"loop_factory": event_loop_factory}) as client:
        yield client


def test_clean_migration_and_real_http_readiness(real_client):
    assert real_client.get("/health/live").status_code == 200
    assert real_client.get("/health/ready").json()["status"] == "ready"


def test_missing_or_empty_schema_version_rejected_then_upgrade_recovers(
    real_client, migrated_database, database_url
):
    command.downgrade(migrated_database, "base")
    try:
        response = real_client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["reason"] == "schema_not_ready"
        assert real_client.get("/health/live").status_code == 200
        engine = create_engine(database_url)
        try:
            with engine.begin() as connection:
                connection.execute(text("DROP TABLE public.alembic_version"))
        finally:
            engine.dispose()
        response = real_client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["reason"] == "schema_not_ready"
    finally:
        command.upgrade(migrated_database, "head")
    assert real_client.get("/health/ready").status_code == 200


def test_timeout_cancels_real_query_then_pool_recovers(real_app, real_client):
    real_app.state.settings.readiness_timeout_seconds = 0.1
    database = real_app.state.database
    original = database.probe

    async def delayed_query():
        async with database.engine.connect() as connection:
            await connection.execute(text("SELECT pg_sleep(5)"))

    database.probe = delayed_query
    start = time.perf_counter()
    try:
        response = real_client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["reason"] == "database_timeout"
        assert time.perf_counter() - start < 2
    finally:
        database.probe = original
        real_app.state.settings.readiness_timeout_seconds = 1
    assert real_client.get("/health/ready").status_code == 200


def test_pool_exhaustion_is_bounded_and_recovers(real_app, real_client):
    real_app.state.settings.readiness_timeout_seconds = 0.1
    engine = real_app.state.database.engine

    async def acquire_all():
        return [await engine.connect() for _ in range(5)]

    async def release_all(connections):
        await asyncio.gather(*(connection.close() for connection in connections))

    held = real_client.portal.call(acquire_all)
    start = time.perf_counter()
    try:
        response = real_client.get("/health/ready")
        assert response.status_code == 503
        assert time.perf_counter() - start < 2
    finally:
        real_client.portal.call(release_all, held)
        real_app.state.settings.readiness_timeout_seconds = 1
    assert real_client.get("/health/ready").status_code == 200


def test_connection_transaction_rollback(real_app, real_client):
    async def rollback_check():
        async with real_app.state.database.engine.connect() as connection:
            await connection.execute(text("CREATE TEMP TABLE rollback_probe (value integer)"))
            await connection.commit()
            transaction = await connection.begin()
            await connection.execute(text("INSERT INTO rollback_probe VALUES (1)"))
            await transaction.rollback()
            assert await connection.scalar(text("SELECT count(*) FROM rollback_probe")) == 0

    real_client.portal.call(rollback_check)


def test_wrong_credentials_rejected(database_url, migrated_database):
    wrong = make_url(database_url).set(password="deliberately-wrong-integration-password")
    settings = Settings(_env_file=None, database_url=wrong.render_as_string(hide_password=False))
    with TestClient(
        create_app(settings), backend_options={"loop_factory": event_loop_factory}
    ) as client:
        assert client.get("/health/live").status_code == 200
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json()["reason"] == "database_unavailable"
        assert "deliberately-wrong" not in response.text
