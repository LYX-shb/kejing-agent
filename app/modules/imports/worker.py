import argparse
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import create_engine, func, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.config import load_settings
from app.modules.identity.models import AuditEvent
from app.modules.imports.models import ImportJob, ImportResult
from app.modules.imports.parser import Extracted, ExtractError, extract_bounded, parser_revision
from app.modules.imports.storage import source_path
from app.observability import configure_logging, logger

LEASE_SECONDS = 60


@dataclass(frozen=True)
class Claim:
    job_id: UUID
    token: UUID
    digest: str
    file_kind: str


def audit(session: Session, job_id: UUID, action: str, outcome: str = "success") -> None:
    session.add(
        AuditEvent(
            actor_id=None,
            action=action,
            outcome=outcome,
            resource_id=job_id,
            request_id="worker_" + job_id.hex,
        )
    )


def claim_one(engine: Engine) -> Claim | None:
    # A slow/dead worker cannot keep a job forever; all times come from the database clock.
    for _ in range(20):
        with Session(engine) as session, session.begin():
            now = session.scalar(select(func.clock_timestamp()))
            job = session.scalar(
                select(ImportJob)
                .where(
                    or_(
                        ImportJob.status == "queued",
                        (ImportJob.status == "running") & (ImportJob.lease_until <= now),
                    )
                )
                .order_by(ImportJob.created_at, ImportJob.id)
                .with_for_update(skip_locked=True)
                .limit(1)
            )
            if job is None:
                return None
            if job.attempts >= 3:
                job.status, job.error_code = "failed", "attempt_limit"
                job.lease_token = job.lease_until = None
                audit(session, job.id, "import.exhausted", "failed")
                continue
            job.status = "running"
            job.attempts += 1
            job.error_code = None
            job.lease_token = uuid4()
            job.lease_until = now + timedelta(seconds=LEASE_SECONDS)
            result = Claim(job.id, job.lease_token, job.file_sha256, job.file_kind)
            audit(session, job.id, "import.claim")
        return result
    return None


def complete(
    engine: Engine, claim: Claim, result: Extracted | None, error_code: str | None = None
) -> bool:
    with Session(engine) as session, session.begin():
        job = session.scalar(
            select(ImportJob).where(ImportJob.id == claim.job_id).with_for_update()
        )
        now = session.scalar(select(func.clock_timestamp()))
        if (
            job is None
            or job.status != "running"
            or job.lease_token != claim.token
            or job.lease_until <= now
        ):
            return False
        # Keep the row valid even if audit storage triggers an intermediate flush.
        job.lease_token = job.lease_until = None
        if result is None:
            job.status, job.error_code = "failed", error_code or "parser_error"
            audit(session, job.id, "import.failed", "failed")
        else:
            session.add(
                ImportResult(
                    job_id=job.id,
                    parser_revision=parser_revision(claim.file_kind),
                    units=result.units,
                    character_count=result.character_count,
                )
            )
            job.status, job.error_code = "succeeded", None
            audit(session, job.id, "import.succeeded")
    return True


def run_once(engine: Engine, root: Path) -> bool:
    claim = claim_one(engine)
    if claim is None:
        return False
    try:
        result = extract_bounded(source_path(root, claim.digest), claim.file_kind, claim.digest)
    except ExtractError as exc:
        complete(engine, claim, None, str(exc))
    else:
        complete(engine, claim, result)
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Consume persisted document extraction tasks")
    parser.add_argument("--once", action="store_true", help="Handle at most one task and exit")
    args = parser.parse_args()
    configure_logging()
    settings = load_settings()
    engine = create_engine(
        settings.database_url.get_secret_value(),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"connect_timeout": 2, "options": "-c statement_timeout=1500"},
    )
    try:
        while True:
            try:
                processed = run_once(engine, settings.import_storage_dir)
            except SQLAlchemyError as exc:
                logger.warning(
                    "import_worker_database_unavailable",
                    extra={"exception_type": type(exc).__name__},
                )
                if args.once:
                    raise SystemExit(1) from None
                processed = False
            if args.once:
                break
            if not processed:
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
