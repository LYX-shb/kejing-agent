import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from app.config import PROJECT_ROOT
from app.database import EXPECTED_SCHEMA_REVISION


@pytest.fixture(scope="session")
def database_url():
    raw = os.environ.get("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("TEST_DATABASE_URL not set; real PostgreSQL integration not executed")
    url = make_url(raw)
    if not url.database or not url.database.startswith("academic_agent_test"):
        pytest.fail("Refusing integration mutations outside an academic_agent_test* database")
    return raw


@pytest.fixture(scope="session")
def migrated_database(database_url):
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = database_url
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    try:
        engine = create_engine(database_url)
        try:
            with engine.connect() as connection:
                assert inspect(connection).get_table_names(schema="public") == [], "Use a clean DB"
            command.upgrade(config, "0001_baseline")
            command.upgrade(config, "head")
            with engine.connect() as connection:
                assert connection.scalar(
                    text("SELECT version_num FROM public.alembic_version")
                ) == (EXPECTED_SCHEMA_REVISION)
        finally:
            engine.dispose()
        yield config
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
