"""Snapshot backup + isolated restore drill for this verified Windows development cluster."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
from local_postgres import BIN, DATA, ROOT, local_path, native_path, read_credentials
from psycopg import sql

sys.path.insert(0, str(ROOT))
from app.config import load_settings
from app.modules.imports.storage import source_path


def manifest(connection) -> dict:
    tables = connection.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    ).fetchall()
    output = {}
    for (table,) in tables:
        rows = connection.execute(
            sql.SQL("SELECT row_to_json(t)::text FROM public.{} AS t").format(sql.Identifier(table))
        ).fetchall()
        digest = hashlib.sha256("\n".join(sorted(row[0] for row in rows)).encode()).hexdigest()
        output[table] = {"rows": len(rows), "content_sha256": digest}
    return output


def main() -> None:
    if os.name != "nt":
        raise RuntimeError("This helper is restricted to the project Windows cluster")
    config = load_settings()
    credentials = read_credentials()
    from sqlalchemy.engine import make_url

    url = make_url(config.database_url.get_secret_value())
    if (
        url.host != credentials["host"]
        or url.port != credentials["port"]
        or url.database != "academic_agent"
    ):
        raise RuntimeError("Refusing an unknown source database")
    name = "academic_agent_restore_" + uuid4().hex
    folder = local_path(ROOT / ".local" / "backups" / name)
    folder.mkdir(parents=True, exist_ok=False)
    dump = folder / "database.dump"
    connect = dict(host=credentials["host"], port=credentials["port"], connect_timeout=5)
    pg_env = {
        **os.environ,
        "PGHOST": credentials["host"],
        "PGPORT": str(credentials["port"]),
        "PGUSER": credentials["app_user"],
        "PGPASSWORD": credentials["app_password"],
        "PGCLIENTENCODING": "UTF8",
    }
    created = False
    with psycopg.connect(
        **connect,
        dbname="postgres",
        user=credentials["admin_user"],
        password=credentials["admin_password"],
        autocommit=True,
    ) as admin:
        actual = Path(admin.execute("SHOW data_directory").fetchone()[0])
        if not actual.samefile(DATA):
            raise RuntimeError("Refusing a cluster outside this checkout")
        try:
            with psycopg.connect(
                **connect,
                dbname=url.database,
                user=credentials["admin_user"],
                password=credentials["admin_password"],
            ) as source:
                source.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                snapshot = source.execute("SELECT pg_export_snapshot()").fetchone()[0]
                expected = manifest(source)
                hashes = [
                    row[0] for row in source.execute("SELECT DISTINCT file_sha256 FROM import_jobs")
                ]
                subprocess.run(
                    [
                        str(native_path(BIN / "pg_dump.exe")),
                        "--format=custom",
                        "--no-owner",
                        "--no-acl",
                        "--snapshot=" + snapshot,
                        "--file=" + str(native_path(dump)),
                        "--dbname=" + url.database,
                    ],
                    env=pg_env,
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=60,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                for digest in hashes:
                    original = source_path(config.import_storage_dir, digest)
                    if hashlib.sha256(original.read_bytes()).hexdigest() != digest:
                        raise RuntimeError("Source blob integrity mismatch")
                    target = source_path(folder / "imports", digest)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(original, target)
            admin.execute(
                sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0").format(
                    sql.Identifier(name), sql.Identifier(credentials["app_user"])
                )
            )
            created = True
            subprocess.run(
                [
                    str(native_path(BIN / "pg_restore.exe")),
                    "--exit-on-error",
                    "--no-owner",
                    "--no-acl",
                    "--dbname=" + name,
                    str(native_path(dump)),
                ],
                env=pg_env,
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=60,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            with psycopg.connect(
                **connect,
                dbname=name,
                user=credentials["app_user"],
                password=credentials["app_password"],
            ) as restored:
                actual = manifest(restored)
                assert actual == expected, "Restored table content differs"
                revision = restored.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            assert all(
                hashlib.sha256(source_path(folder / "imports", h).read_bytes()).hexdigest() == h
                for h in hashes
            )
            result = dict(
                run_at_utc=datetime.now(UTC).isoformat(),
                schema_revision=revision,
                restore_equal=True,
                source_blobs_verified=len(hashes),
                tables=expected,
                restore_database_removed=True,
                backup_scope="database snapshot and referenced immutable source blobs",
            )
            (folder / "verification.json").write_text(json.dumps(result, indent=2), encoding="utf8")
            target = ROOT / ".local" / "delivery" / "backup-verification.json"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(result, indent=2), encoding="utf8")
            print(f"Verified {len(expected)} tables and {len(hashes)} source blobs.")
            print(f"Backup: .local/backups/{name}")
        finally:
            # Only the unique database created by this invocation in the verified cluster.
            if created:
                admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Backup drill failed (" + type(exc).__name__ + ").", file=sys.stderr)
        raise SystemExit(1) from None
