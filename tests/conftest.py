import io
import logging

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.database import event_loop_factory
from app.main import create_app
from app.observability import JsonFormatter, logger


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        app_env="test",
        database_url="postgresql+psycopg://unit:unit@127.0.0.1:1/unreachable",
        readiness_timeout_seconds=0.05,
    )


@pytest.fixture
def app(settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app, backend_options={"loop_factory": event_loop_factory}) as client:
        yield client


@pytest.fixture
def log_output():
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    try:
        yield output
    finally:
        logger.removeHandler(handler)
