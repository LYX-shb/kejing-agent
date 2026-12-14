"""Windows: verify a real API process across a stop/restart of this project's database."""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psycopg
from local_postgres import (
    DATA,
    ROOT,
    RUNTIME,
    is_running,
    pg_command,
    read_credentials,
    require_success,
    start_cluster,
)
from sqlalchemy import URL


def main() -> int:
    credentials = read_credentials()
    if not is_running():
        raise RuntimeError("Start the project database before running this fault verification")
    with psycopg.connect(
        host=credentials["host"],
        port=credentials["port"],
        dbname="postgres",
        user=credentials["admin_user"],
        password=credentials["admin_password"],
        connect_timeout=3,
    ) as connection:
        if not Path(connection.execute("SHOW data_directory").fetchone()[0]).samefile(DATA):
            raise RuntimeError("Refusing to stop a database outside the project cluster")
    with socket.socket() as probe:
        probe.settimeout(1)
        if probe.connect_ex(("127.0.0.1", 8000)) == 0:
            raise RuntimeError("Port 8000 is occupied; stop the API before fault verification")

    url = URL.create(
        "postgresql+psycopg",
        username=credentials["app_user"],
        password=credentials["app_password"],
        host=credentials["host"],
        port=credentials["port"],
        database=credentials["database"],
    )
    child_env = {
        **os.environ,
        "DATABASE_URL": url.render_as_string(hide_password=False),
        "APP_ENV": "test",
        "PYTHONUTF8": "1",
    }
    transcript_path = ROOT / ".local" / "foundation-smoke.log"
    records = []
    process = None
    with transcript_path.open("w", encoding="utf-8") as transcript:
        try:
            subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=ROOT,
                env=child_env,
                stdout=transcript,
                stderr=subprocess.STDOUT,
                check=True,
                timeout=30,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            process = subprocess.Popen(
                [sys.executable, "-m", "app"],
                cwd=ROOT,
                env=child_env,
                stdin=subprocess.DEVNULL,
                stdout=transcript,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            with httpx.Client(
                base_url="http://127.0.0.1:8000", timeout=5, trust_env=False
            ) as client:
                deadline = time.monotonic() + 15
                while True:
                    if process.poll() is not None:
                        raise RuntimeError("API process failed; inspect the local transcript")
                    try:
                        if client.get("/health/live").status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    if time.monotonic() >= deadline:
                        raise RuntimeError("API process did not become alive")
                    time.sleep(0.1)

                def check(phase: str, live_status: int, ready_status: int) -> None:
                    live = client.get("/health/live")
                    start = time.perf_counter()
                    ready = client.get("/health/ready", headers={"X-Request-ID": f"smoke-{phase}"})
                    elapsed = round((time.perf_counter() - start) * 1000, 2)
                    assert live.status_code == live_status
                    assert ready.status_code == ready_status
                    assert ready.json()["request_id"] == ready.headers["X-Request-ID"]
                    assert elapsed < 4000
                    records.append(
                        {
                            "phase": phase,
                            "live": live.status_code,
                            "ready": ready.status_code,
                            "ready_duration_ms": elapsed,
                            "reason": ready.json()["reason"],
                        }
                    )

                check("before-stop", 200, 200)
                require_success(
                    pg_command("pg_ctl", "-D", str(DATA), "-m", "fast", "-w", "-t", "30", "stop"),
                    "Fault verification database stop",
                )
                check("database-stopped", 200, 503)
                start_cluster(credentials)
                check("after-restart", 200, 200)
        finally:
            try:
                start_cluster(credentials)
            finally:
                if process is not None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=5)

    captured = transcript_path.read_text(encoding="utf-8")
    assert credentials["app_password"] not in captured
    assert credentials["admin_password"] not in captured
    assert "smoke-database-stopped" in captured
    result = {
        "real_http_fault_verification": records,
        "log_secret_check": "passed",
        "database_restored": is_running(),
        "api_process_stopped": process.poll() is not None,
    }
    (RUNTIME.parent / "foundation-smoke-result.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (
        OSError,
        RuntimeError,
        psycopg.Error,
        subprocess.SubprocessError,
        AssertionError,
    ) as exc:
        print(
            f"Foundation smoke failed ({type(exc).__name__}); inspect .local logs.", file=sys.stderr
        )
        raise SystemExit(1) from None
