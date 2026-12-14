"""Create clearly synthetic local demo accounts and plans. Never seed production."""

import asyncio
import hashlib
import json
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, load_settings
from app.database import Database, event_loop_factory
from app.modules.identity.models import User
from app.modules.identity.schemas import AccountInput
from app.modules.identity.security import verify_password
from app.modules.identity.service import provision_account
from app.modules.imports.models import ImportJob, ImportResult
from app.modules.imports.parser import PARSER_REVISION
from app.modules.imports.schemas import PlanScope
from app.modules.imports.storage import save_source
from app.modules.publications.models import PublicationEvent, PublicationPointer, SourceRelease
from app.modules.publications.plan_review import review_plan
from app.modules.publications.rule_models import RuleEvent, RulePointer, RuleVersion
from app.modules.publications.rules import build_rules
from app.modules.publications.service import digest_json, scope_key, snapshot_manifest


async def accounts(settings, values):
    database = Database(settings)
    try:
        await database.probe()
        ids = {}
        for role, value in values.items():
            async with database.sessions() as session:
                user = await session.scalar(select(User).where(User.username == value["username"]))
                if user is None:
                    user = await provision_account(
                        session, AccountInput.model_validate(value), role
                    )
                elif (
                    not user.is_active
                    or user.role != role
                    or not verify_password(value["password"], user.password_hash)
                ):
                    raise RuntimeError(
                        "Existing demo account differs; use local account management"
                    )
                ids[role] = user.id
        return ids
    finally:
        await database.close()


def demo_text(major, core, elective, elective_name, elective_codes):
    header = "课程号\t课程名称\t学分\t建议修读学年\t学期\t考试方式\t课程性质\t课程类别"
    minimum = 1 + core + elective + 0.5
    lines = [
        f"2024{major}执行计划",
        "合成演示资料，用于功能验证，非学校正式培养方案",
        f"计划学制\t4 年\t最低毕业学分\t{minimum}\t授予学位",
        "1.\t通识教育 1 学分",
        "(1)\t通识必修 1 学分",
        header,
        "010001\t大学英语\t1\t2024-2025\t1\t\t必修\t通识必修",
        f"2.\t专业教育 {core + elective} 学分",
        f"(1)\t专业核心 {core} 学分",
        header,
        f"000101\t程序设计基础\t{core}\t2024-2025\t1\t\t必修\t专业核心",
        f"(2)\t专业模块课 {elective} 学分",
        f"1)\t任选模块 {elective} 学分",
        header,
        f"{elective_codes[0]}\t{elective_name}Ⅰ\t{elective}\t2025-2026\t1\t\t选修\t专业选修",
        f"{elective_codes[1]}\t{elective_name}Ⅱ\t{elective}\t2025-2026\t2\t\t选修\t专业选修",
        "3.\t实践教育 .5 学分",
        "(1)\t实验教学 .5 学分",
        header,
        "100001\t程序设计实验\t0.5\t2025-2026\t1\t\t实践\t实验教学",
    ]
    return "\n".join(lines)


def main():
    settings = load_settings()
    if settings.app_env == "production":
        raise RuntimeError("Synthetic demo seeding is disabled in production")
    target = PROJECT_ROOT / ".local" / "demo-accounts.json"
    if target.exists():
        values = json.loads(target.read_text(encoding="utf8"))
    else:
        values = {
            role: dict(username="kejing_demo_" + role, password=secrets.token_urlsafe(24))
            for role in ["admin", "member"]
        }
    with asyncio.Runner(loop_factory=event_loop_factory) as runner:
        ids = runner.run(accounts(settings, values))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(values, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    engine = create_engine(settings.database_url.get_secret_value(), hide_parameters=True)
    for major, core, elective, title, codes in [
        ("演示软件工程", 3, 3, "软件工程", ("000102", "000103")),
        ("演示数据科学", 2, 4, "数据分析", ("000201", "000202")),
    ]:
        scope = PlanScope(
            school="课径演示学校",
            college="合成信息学院",
            major=major,
            admission_year=2024,
            source_version="demo-v1",
            source="课径合成演示模板，非学校正式培养方案",
        )
        text = demo_text(major, core, elective, title, codes)
        raw = text.encode()
        file_digest = save_source(settings.import_storage_dir, raw)
        units = [{"locator": "page:1/part:1", "text": text}]
        manifest = snapshot_manifest(
            scope.model_dump(), file_digest, PARSER_REVISION, units, len(text)
        )
        with Session(engine) as session, session.begin():
            existing = session.scalar(
                select(SourceRelease).where(
                    SourceRelease.scope_key == scope_key(scope),
                    SourceRelease.version_label == "demo-v1",
                )
            )
            if existing:
                print(major + ": existing synthetic version retained")
                continue
            now = datetime.now(UTC)
            job = ImportJob(
                id=uuid4(),
                fingerprint=hashlib.sha256(raw + major.encode()).hexdigest(),
                file_sha256=file_digest,
                file_kind="txt",
                byte_count=len(raw),
                scope=scope.model_dump(),
                created_by=ids["admin"],
                status="succeeded",
            )
            session.add(job)
            session.flush()
            session.add(
                ImportResult(
                    job_id=job.id,
                    parser_revision=PARSER_REVISION,
                    units=units,
                    character_count=len(text),
                )
            )
            source = SourceRelease(
                id=uuid4(),
                import_job_id=job.id,
                scope_key=scope_key(scope),
                version_label="demo-v1",
                manifest_sha256=manifest,
                scope=scope.model_dump(),
                file_sha256=file_digest,
                parser_revision=PARSER_REVISION,
                units=units,
                character_count=len(text),
                created_by=ids["admin"],
                review_status="approved",
                reviewed_by=ids["admin"],
                reviewed_at=now,
                review_note="合成模板，仅用于本地演示",
            )
            session.add(source)
            session.flush()
            rules = build_rules(source.id, manifest, scope, review_plan(units, major, 2024))
            assert not rules.blocking_issues
            version = RuleVersion(
                id=uuid4(),
                source_release_id=source.id,
                scope_key=source.scope_key,
                rules_revision=rules.rules_revision,
                content_sha256=digest_json(rules.model_dump(mode="json")),
                payload=rules.model_dump(mode="json"),
                review_status="approved",
                reviewed_by=ids["admin"],
                reviewed_at=now,
                review_note="合成结构演示，毕业条件仍未知",
                created_by=ids["admin"],
            )
            session.add(version)
            session.flush()
            session.add_all(
                [
                    PublicationPointer(
                        scope_key=source.scope_key, release_id=source.id, generation=1
                    ),
                    PublicationEvent(
                        scope_key=source.scope_key,
                        generation=1,
                        release_id=source.id,
                        action="publish",
                        reason="合成演示初始化",
                        actor_id=ids["admin"],
                    ),
                    RulePointer(
                        scope_key=source.scope_key, rule_version_id=version.id, generation=1
                    ),
                    RuleEvent(
                        scope_key=source.scope_key,
                        generation=1,
                        rule_version_id=version.id,
                        action="activate",
                        reason="合成演示初始化",
                        actor_id=ids["admin"],
                    ),
                ]
            )
        print(major + ": synthetic demo ready")
    engine.dispose()
    print("Demo credentials saved only in .local/demo-accounts.json")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Demo setup failed (" + type(exc).__name__ + ").", file=sys.stderr)
        raise SystemExit(1) from None
