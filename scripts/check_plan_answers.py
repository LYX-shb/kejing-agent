"""Read-only, fixed expectations for the private SCAU 2024 review dataset.

No login or external provider. Use the same snapshot integrity check and offline answer
function as the HTTP service. This script does not assess model quality or issue approval.
"""

import asyncio
import json
import sys
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import select, text

from app.config import load_settings
from app.database import Database, event_loop_factory
from app.modules.assistant.graph import fixed_run
from app.modules.assistant.tools import ToolContext
from app.modules.catalog import access
from app.modules.catalog.comparison import compare_plans
from app.modules.publications.models import SourceRelease
from app.modules.publications.rule_models import RuleVersion
from app.modules.publications.rule_schemas import RuleContentView, RuleVersionView
from app.modules.publications.rule_service import checked

# Minimum, general, professional, practical, and course count from the offline review sheet.
EXPECTED = {
    "计算机科学与技术": ("159.5", "47", "75", "37.5", 104),
    "信息与计算科学": ("159", "47", "76", "36", 97),
    "软件工程[软件]": ("160", "47", "76", "37", 109),
    "信息管理与信息系统": ("152.5", "51", "70", "31.5", 88),
    "数据科学与大数据技术": ("161", "47", "75.5", "38.5", 103),
    "大数据管理与应用": ("151", "51", "67.5", "32.5", 86),
    "统计学": ("153", "47", "73", "33", 87),
    "数学与应用数学": ("161", "47", "81", "33", 94),
}


async def verify() -> dict:
    settings = load_settings()
    if settings.app_env == "production":
        raise RuntimeError("Use the local review database")
    database = Database(settings)
    plans = {}
    sources = {}
    try:
        async with database.sessions() as session:
            await session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            for version, source in (
                await session.execute(
                    select(RuleVersion, SourceRelease).join(
                        SourceRelease, RuleVersion.source_release_id == SourceRelease.id
                    )
                )
            ).all():
                scope = source.scope
                if not (
                    scope["school"] == "华南农业大学"
                    and scope["admission_year"] == 2024
                    and scope["college"] == "数学与信息学院（软件学院）"
                ):
                    continue
                name = scope["major"]
                assert name not in plans, "Multiple versions require a pinned review fixture"
                row, content = await checked(session, version.id)
                plan = RuleContentView(version=RuleVersionView.model_validate(row), content=content)
                plans[name] = plan
                sources[name] = SimpleNamespace(
                    id=source.id, manifest_sha256=source.manifest_sha256, units=source.units
                )
                assert source.review_status == plan.version.review_status == "pending"
            assert set(plans) == set(EXPECTED)
            assert not {p["rule_version_id"] for p in await access.list_plans(session)} & {
                str(p.version.id) for p in plans.values()
            }
    finally:
        await database.close()

    def context(*names):
        return ToolContext(
            plans={str(plans[n].version.id): plans[n] for n in names},
            sources={str(plans[n].version.id): sources[n] for n in names},
        )

    checks = 0
    exact_lookups = 0
    for name, (minimum, general, professional, practical, count) in EXPECTED.items():
        p = plans[name]
        assert len(p.content.courses) == count
        # These probes test consistency with the stored rows, not parser quality.
        for entry in p.content.courses:
            course = entry.course
            for keyword in (course.code, f"《{course.name}》"):
                ctx = context(name)
                reply = await fixed_run(ctx, keyword + "多少学分？")
                expected = f"{course.code}，{course.nature} {course.credits} 学分"
                assert expected in reply["answer"], (name, keyword, expected)
                assert any(
                    ctx.evidence[i]["locator"] == course.locator
                    and ctx.evidence[i]["source_release_id"] == str(p.content.release_id)
                    for i in reply["citation_ids"]
                ), (name, keyword, course.locator)
                exact_lookups += 1
        for query, value in [
            ("毕业至少要多少学分？", minimum),
            ("通识教育要求多少学分？", general),
            ("专业教育修多少学分？", professional),
            ("实践教育要求几学分？", practical),
        ]:
            ctx = context(name)
            reply = await fixed_run(ctx, query)
            assert f" {value} 学分" in reply["answer"], (name, query, reply["answer"])
            assert len(reply["citation_ids"]) == 1
            hit = ctx.evidence[reply["citation_ids"][0]]
            assert hit["source_release_id"] == str(p.content.release_id) and value in hit["text"]
            checks += 1
        ctx = context(name)
        reply = await fixed_run(ctx, "专业核心课有哪些？")
        assert "未能核对" not in reply["answer"]
        assert (
            len(reply["citation_ids"])
            == sum("专业核心" in e.course.path for e in p.content.courses)
            > 0
        )
        checks += 1

    pairs = 0
    collisions = set()
    collision_cases = 0
    for a, b in combinations(plans, 2):
        out = compare_plans([plans[a], plans[b]])
        assert (
            sum(len(group) for group in out["all_courses"].values())
            == EXPECTED[a][-1] + EXPECTED[b][-1]
        )
        assert sum(len(s["requirements"]) for s in out["plans"]) == sum(
            len(plans[n].content.rules) for n in (a, b)
        )
        assert set(out["common_codes"]) == (
            {e.course.code for e in plans[a].content.courses}
            & {e.course.code for e in plans[b].content.courses}
        )
        right = {}
        for entry in plans[b].content.courses:
            right.setdefault(entry.course.name, []).append(entry.course)
        for entry in plans[a].content.courses:
            first = entry.course
            for second in right.get(first.name, []):
                if first.code == second.code:
                    continue
                collisions.add(first.name)
                ctx = context(a, b)
                reply = await fixed_run(ctx, f"《{first.name}》有什么区别？")
                assert first.name in out["same_name_different_codes"]
                assert len(reply["citation_ids"]) == 2
                for major, course in ((a, first), (b, second)):
                    expected = f"{course.code}，{course.nature} {course.credits} 学分"
                    assert expected in reply["answer"], (a, b, first.name)
                    assert any(
                        ctx.evidence[i]["rule_version_id"] == str(plans[major].version.id)
                        and ctx.evidence[i]["locator"] == course.locator
                        for i in reply["citation_ids"]
                    )
                collision_cases += 1
        pairs += 1
    assert len(collisions) == 18 and collision_cases == 45
    two = ("计算机科学与技术", "信息与计算科学")
    ctx = context(*two)
    answer = await fixed_run(ctx, "两个专业的操作系统有什么区别？")
    for fragment in ["611251，必修 3 学分", "611249，选修 2 学分", "2025-2026", "2026-2027"]:
        assert fragment in answer["answer"]
    assert {ctx.evidence[i]["locator"] for i in answer["citation_ids"]} == {
        "page:3/line:7",
        "page:3/line:32",
    }
    credit = await fixed_run(context(*two), "课程号617016为什么学分不同？")
    assert all(t in credit["answer"] for t in ["实践 6 学分", "实践 8 学分", "无法确认"])
    for question in ["操作系统教材相同吗？", "操作系统同卷考试吗？", "操作系统能互认吗？"]:
        assert "无法确认" in (await fixed_run(context(*two), question))["answer"]
    assert (await fixed_run(context(*two), "2026级的专业核心课有哪些？"))["mode"] == "needs_info"
    assert (await fixed_run(context(*two), "我还差几学分？"))["mode"] == "needs_info"
    return dict(
        plans=len(plans),
        course_rows=sum(len(p.content.courses) for p in plans.values()),
        requirements=sum(len(p.content.rules) for p in plans.values()),
        pairs=pairs,
        exact_lookups=exact_lookups,
        same_name_groups=len(collisions),
        same_name_pair_cases=collision_cases,
        single_plan_checks=checks,
        comparison_cases=2,
        unknown_and_clarification_cases=5,
        status="pending",
        model_calls=0,
    )


if __name__ == "__main__":
    with asyncio.Runner(loop_factory=event_loop_factory) as runner:
        print(json.dumps(runner.run(verify())))
