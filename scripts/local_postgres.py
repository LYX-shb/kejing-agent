"""Manage only this project's Windows development PostgreSQL cluster."""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen
from zipfile import ZipFile

import psycopg
from psycopg import sql
from sqlalchemy import URL

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
RUNTIME = LOCAL / "postgres"
DATA = RUNTIME / "data"
BIN = RUNTIME / "pgsql" / "bin"
LOG = RUNTIME / "postgres.log"
CREDENTIALS = RUNTIME / "credentials.json"
MANIFEST = ROOT / "scripts" / "postgres-binaries.json"


def local_path(path: Path) -> Path:
    """Reject runtime paths that escape this checkout, including through junctions."""
    resolved = path.resolve()
    if not LOCAL.resolve().is_relative_to(ROOT) or not resolved.is_relative_to(LOCAL.resolve()):
        raise RuntimeError("Runtime path is outside the project's .local directory.")
    return resolved


def native_path(path: Path) -> Path:
    """Use an ASCII Windows short path for native PostgreSQL under a Chinese checkout."""
    existing = local_path(path)
    suffix = []
    while not existing.exists():
        suffix.append(existing.name)
        existing = existing.parent
    buffer = ctypes.create_unicode_buffer(32768)
    get_short_path = ctypes.windll.kernel32.GetShortPathNameW
    get_short_path.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
    get_short_path.restype = ctypes.c_uint
    if not get_short_path(str(existing), buffer, len(buffer)):
        raise RuntimeError("Cannot resolve the native PostgreSQL runtime path.")
    result = Path(buffer.value).joinpath(*reversed(suffix))
    if not str(result).isascii():
        raise RuntimeError("This PostgreSQL runtime requires an ASCII Windows short-path alias.")
    return result


def pg_command(name: str, *arguments: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run a PostgreSQL helper without a visible console or secret-bearing command line."""
    native_arguments = []
    for argument in arguments:
        if argument.startswith("--pwfile="):
            native_arguments.append(f"--pwfile={native_path(Path(argument.split('=', 1)[1]))}")
        elif Path(argument).is_absolute():
            native_arguments.append(str(native_path(Path(argument))))
        else:
            native_arguments.append(argument)
    # Windows server descendants can inherit pipe handles after pg_ctl exits.
    # A file transcript allows the helper to return without waiting for EOF
    # from the long-lived PostgreSQL server.
    output_path = RUNTIME / f"{name}-output.log"
    with output_path.open("ab") as output:
        offset = output.tell()
        result = subprocess.run(
            [str(native_path(BIN / f"{name}.exe")), *native_arguments],
            cwd=native_path(RUNTIME),
            env={**os.environ, "PGCLIENTENCODING": "UTF8"},
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    with output_path.open("rb") as output:
        output.seek(offset)
        transcript = output.read().decode("utf-8", errors="replace")
    return subprocess.CompletedProcess(result.args, result.returncode, transcript, "")


def require_success(result: subprocess.CompletedProcess, operation: str) -> None:
    if result.returncode:
        # initdb and pg_ctl don't receive passwords in arguments. Retain their
        # diagnostic output locally without returning arbitrary text to callers.
        (RUNTIME / "helper-error.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        raise RuntimeError(f"{operation} failed; inspect .local/postgres/helper-error.log.")


def ensure_binaries() -> None:
    """Download the pinned vendor archive and extract only server/client runtime files."""
    spec = json.loads(MANIFEST.read_text(encoding="utf-8"))
    marker = RUNTIME / "installed.json"
    if (BIN / "postgres.exe").exists() and marker.exists():
        if json.loads(marker.read_text(encoding="utf-8"))["sha256"] == spec["sha256"]:
            return
        raise RuntimeError("Installed binary pin differs; inspect it before changing versions.")
    archive = local_path(LOCAL / "downloads" / spec["filename"])
    archive.parent.mkdir(parents=True, exist_ok=True)
    if not archive.exists():
        partial = local_path(archive.with_suffix(".partial"))
        with urlopen(spec["url"], timeout=30) as response, partial.open("wb") as output:
            if urlparse(response.url).hostname != "get.enterprisedb.com":
                raise RuntimeError("Unexpected PostgreSQL download host.")
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
        partial.replace(archive)
    with archive.open("rb") as source:
        actual = hashlib.file_digest(source, "sha256").hexdigest()
    if actual != spec["sha256"]:
        raise RuntimeError("PostgreSQL archive checksum does not match the project pin.")
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive) as bundle:
        for entry in bundle.infolist():
            if not entry.filename.startswith(("pgsql/bin/", "pgsql/lib/", "pgsql/share/")):
                continue
            local_path(RUNTIME / entry.filename)
            bundle.extract(entry, RUNTIME)
    marker.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8")


def read_credentials() -> dict:
    return json.loads(CREDENTIALS.read_text(encoding="utf-8"))


def initialize_cluster() -> dict:
    """Create an isolated SCRAM-authenticated cluster; preserve existing data and secrets."""
    local_path(RUNTIME).mkdir(parents=True, exist_ok=True)
    if not CREDENTIALS.exists():
        if DATA.exists() and any(DATA.iterdir()):
            raise RuntimeError("Existing cluster has no credentials file; refusing to overwrite.")
        credentials = {
            "host": "127.0.0.1",
            "port": 25432,
            "admin_user": "academic_admin",
            "admin_password": secrets.token_urlsafe(32),
            "app_user": "academic_app",
            "app_password": secrets.token_urlsafe(32),
            "database": "academic_agent",
        }
        CREDENTIALS.write_text(json.dumps(credentials, indent=2) + "\n", encoding="utf-8")
    credentials = read_credentials()
    if (DATA / "PG_VERSION").exists():
        if (DATA / "PG_VERSION").read_text().strip() != "17":
            raise RuntimeError("Existing PostgreSQL cluster major version is not 17.")
        return credentials
    if DATA.exists() and any(DATA.iterdir()):
        raise RuntimeError("Partial cluster found; inspect it before attempting initialization.")
    password_file = RUNTIME / "init-password.txt"
    password_file.write_text(credentials["admin_password"] + "\n", encoding="utf-8")
    try:
        result = pg_command(
            "initdb",
            "-D",
            str(DATA),
            f"--username={credentials['admin_user']}",
            f"--pwfile={password_file}",
            "--encoding=UTF8",
            "--locale=C",
            "--auth=scram-sha-256",
        )
        require_success(result, "Cluster initialization")
    finally:
        password_file.unlink(missing_ok=True)
    (DATA / "postgresql.auto.conf").write_text(
        "listen_addresses = '127.0.0.1'\n"
        f"port = {credentials['port']}\n"
        "max_connections = 30\nshared_buffers = '32MB'\n"
        "timezone = 'UTC'\npassword_encryption = 'scram-sha-256'\n",
        encoding="utf-8",
    )
    return credentials


def is_running() -> bool:
    if not (DATA / "PG_VERSION").exists():
        return False
    result = pg_command("pg_ctl", "-D", str(DATA), "status")
    if result.returncode not in (0, 3):
        require_success(result, "Cluster status check")
    return result.returncode == 0


def start_cluster(credentials: dict) -> None:
    if is_running():
        return
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex((credentials["host"], credentials["port"])) == 0:
            raise RuntimeError("Development database port is occupied by another process.")
    result = pg_command("pg_ctl", "-D", str(DATA), "-l", str(LOG), "-w", "-t", "30", "start")
    require_success(result, "Cluster start")


def provision_application(credentials: dict) -> None:
    """Use the bootstrap administrator only to create the non-superuser application DB."""
    with psycopg.connect(
        host=credentials["host"],
        port=credentials["port"],
        dbname="postgres",
        user=credentials["admin_user"],
        password=credentials["admin_password"],
        connect_timeout=3,
        autocommit=True,
    ) as connection:
        actual = Path(connection.execute("SHOW data_directory").fetchone()[0]).resolve()
        if not actual.samefile(DATA):
            raise RuntimeError("Connected server is not this project's cluster.")
        app_user = credentials["app_user"]
        if not connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (app_user,)
        ).fetchone():
            connection.execute(
                sql.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} "
                    "NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION"
                ).format(sql.Identifier(app_user), sql.Literal(credentials["app_password"]))
            )
        database = credentials["database"]
        if not connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (database,)
        ).fetchone():
            connection.execute(
                sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0").format(
                    sql.Identifier(database), sql.Identifier(app_user)
                )
            )
        connection.execute(
            sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database))
        )
    env_file = ROOT / ".env"
    if not env_file.exists():
        url = URL.create(
            "postgresql+psycopg",
            username=app_user,
            password=credentials["app_password"],
            host=credentials["host"],
            port=credentials["port"],
            database=database,
        )
        env_file.write_text(
            "# Local credentials generated by scripts/local_postgres.py; do not commit.\n"
            "APP_ENV=development\n"
            f"DATABASE_URL={url.render_as_string(hide_password=False)}\n",
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("setup", "start", "status", "stop"))
    action = parser.parse_args().action
    if sys.platform != "win32":
        parser.error("This helper is for Windows; other platforms can use PostgreSQL separately.")
    local_path(RUNTIME)
    if action == "setup":
        ensure_binaries()
        credentials = initialize_cluster()
        start_cluster(credentials)
        provision_application(credentials)
    else:
        credentials = read_credentials()
        if action == "start":
            start_cluster(credentials)
        elif action == "stop" and is_running():
            require_success(
                pg_command("pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "-t", "30", "stop"),
                "Cluster stop",
            )
    print(
        json.dumps(
            {
                "status": "running" if is_running() else "stopped",
                "host": credentials["host"],
                "port": credentials["port"],
                "database": credentials["database"],
                "application_user": credentials["app_user"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, psycopg.Error, subprocess.TimeoutExpired) as error:
        print(f"Local database operation failed ({type(error).__name__}).", file=sys.stderr)
        if isinstance(error, RuntimeError):
            print(str(error), file=sys.stderr)
        raise SystemExit(1) from None
