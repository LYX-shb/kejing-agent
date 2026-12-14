"""Create one disposable test DB in the verified project cluster and run real DB tests."""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import psycopg
from local_postgres import DATA, read_credentials
from psycopg import sql
from sqlalchemy import URL


def main() -> int:
    credentials = read_credentials()
    name = "academic_agent_test_" + uuid4().hex
    with psycopg.connect(
        host=credentials["host"],
        port=credentials["port"],
        dbname="postgres",
        user=credentials["admin_user"],
        password=credentials["admin_password"],
        connect_timeout=3,
        autocommit=True,
    ) as admin:
        actual = Path(admin.execute("SHOW data_directory").fetchone()[0])
        if not actual.samefile(DATA):
            raise RuntimeError("Refusing to create a test database outside the project cluster")
        admin.execute(
            sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0").format(
                sql.Identifier(name), sql.Identifier(credentials["app_user"])
            )
        )
        try:
            url = URL.create(
                "postgresql+psycopg",
                username=credentials["app_user"],
                password=credentials["app_password"],
                host=credentials["host"],
                port=credentials["port"],
                database=name,
            )
            result = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-m", "integration"],
                cwd=Path(__file__).resolve().parents[1],
                env={
                    **os.environ,
                    "TEST_DATABASE_URL": url.render_as_string(hide_password=False),
                    "PYTHONUTF8": "1",
                },
                check=False,
            )
            return result.returncode
        finally:
            # Only the unique database this invocation created; never the development database.
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, psycopg.Error) as exc:
        print(f"Integration setup failed ({type(exc).__name__}).", file=sys.stderr)
        raise SystemExit(1) from None
