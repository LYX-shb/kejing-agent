"""Verify isolated dependencies and the real database without exposing secrets."""

from __future__ import annotations

import json
import sys
from importlib.metadata import version
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine, make_url, text

ROOT = Path(__file__).resolve().parents[1]


class DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")
    database_url: SecretStr


def verify_database(settings: DatabaseSettings) -> dict:
    """Use the application role to check connectivity, temporary writes and rollback."""
    url = make_url(settings.database_url.get_secret_value())
    credentials = json.loads(
        (ROOT / ".local/postgres/credentials.json").read_text(encoding="utf-8")
    )
    if (url.drivername, url.host, url.port, url.database, url.username) != (
        "postgresql+psycopg",
        "127.0.0.1",
        credentials["port"],
        "academic_agent",
        "academic_app",
    ):
        raise RuntimeError("Verification only accepts this project's local development database.")
    engine = create_engine(
        url,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )
    try:
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT current_database(), current_user, current_setting('server_version'), "
                    "rolsuper, rolcreatedb, rolcreaterole "
                    "FROM pg_roles WHERE rolname = current_user"
                )
            ).one()
            if any(row[3:]):
                raise RuntimeError("The application role has administrative privileges.")
            connection.execute(text("CREATE TEMP TABLE setup_probe (value integer)"))
            connection.commit()
            transaction = connection.begin()
            connection.execute(text("INSERT INTO setup_probe VALUES (1)"))
            transaction.rollback()
            count = connection.execute(text("SELECT count(*) FROM setup_probe")).scalar_one()
            if count != 0:
                raise RuntimeError("Rollback verification failed.")
            return {
                "database": row[0],
                "user": row[1],
                "postgresql": row[2],
                "non_admin_role": True,
                "temporary_write_and_rollback": True,
            }
    finally:
        engine.dispose()


def main() -> int:
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Run with this project's isolated .venv Python.")
    result = {
        "python": sys.version.split()[0],
        "isolated_environment": True,
        "dependencies": {
            name: version(name)
            for name in (
                "fastapi",
                "uvicorn",
                "SQLAlchemy",
                "alembic",
                "psycopg",
                "pydantic-settings",
                "pytest",
                "httpx",
                "ruff",
            )
        },
        "real_database": verify_database(DatabaseSettings()),
    }
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        # Avoid printing a connection string or validation input containing secrets.
        print(f"Environment verification failed ({type(error).__name__}).", file=sys.stderr)
        raise SystemExit(1) from None
