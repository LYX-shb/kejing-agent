import asyncio
from uuid import uuid4

from app.modules.assistant.graph import fixed_run
from app.modules.catalog.comparison import compare_plans
from app.modules.studies.calculator import calculate
from app.modules.studies.schemas import StudyInput, StudyRecord
from tests.api.test_assistant import context


def two_versions():
    ctx = context()
    first = next(iter(ctx.plans))
    a = ctx.plans[first]
    b = a.model_copy(deep=True)
    b.version.id = uuid4()
    b.content.scope = b.content.scope.model_copy(update={"major": "另一专业"})
    b.content.release_id = uuid4()
    second = str(b.version.id)
    ctx.plans[second] = b
    from types import SimpleNamespace

    for key, view, code, credit, nature in [
        (first, a, "611251", "3", "必修"),
        (second, b, "611249", "2", "选修"),
    ]:
        from decimal import Decimal

        c = view.content.courses[0].course
        c.name = "操作系统"
        c.code = code
        c.nature = nature
        c.credits = Decimal(credit)
        c.locator = "page:3/line:2"
        ctx.sources[key] = SimpleNamespace(
            id=view.content.release_id,
            manifest_sha256="a" * 64,
            units=[
                {"locator": "page:3/part:1", "text": "课程号\n" + code + "\t操作"},
                {
                    "locator": "page:3/part:2",
                    "text": "系统\t" + credit + "\t2024-2025\t1\t\t" + nature + "\t专业选修",
                },
            ],
        )
    return ctx


def test_named_course_answers_use_exact_rows_across_parts_and_versions():
    ctx = two_versions()
    result = asyncio.run(fixed_run(ctx, "两个专业的操作系统有什么区别？"))
    assert "611251" in result["answer"] and "必修 3 学分" in result["answer"]
    assert "611249" in result["answer"] and "选修 2 学分" in result["answer"]
    cited = [ctx.evidence[k] for k in result["citation_ids"]]
    assert {e["rule_version_id"] for e in cited} == set(ctx.plans)
    assert all("操作系统" in e["text"] and e["locator"] == "page:3/line:2" for e in cited)
    assert "操作系统" in ctx.artifacts["comparison"]["same_name_different_codes"]


def test_unknown_and_incomplete_input_never_authorize_inference():
    ctx = two_versions()
    for question in ("操作系统的教材一样吗？", "操作系统同卷考试吗？", "操作系统能互认吗？"):
        answer = asyncio.run(fixed_run(ctx, question))
        assert "无法确认" in answer["answer"]
    missing = asyncio.run(fixed_run(two_versions(), "我还差哪些学分？"))
    assert missing["mode"] == "needs_info" and not missing["citation_ids"]


def test_bad_course_line_does_not_create_false_evidence():
    ctx = two_versions()
    for src in ctx.sources.values():
        src.units[0]["text"] = "课程号\n000111\t其他"
    output = asyncio.run(fixed_run(ctx, "操作系统几学分？"))
    assert "611251" not in output["answer"] and "611249" not in output["answer"]
    assert not any("/line:" in c["locator"] for c in ctx.evidence.values())


def test_full_requirements_and_course_schedule_are_preserved():
    ctx = two_versions()
    result = compare_plans(list(ctx.plans.values()))
    assert all(len(p["requirements"]) == 3 for p in result["plans"])
    assert result["all_courses"]["611251"][0]["academic_year"] == "2024-2025"
    assert "611251" not in result["common_codes"]


def test_elective_shortfall_does_not_label_all_unselected_courses_as_required():
    ctx = context()
    plan = next(iter(ctx.plans.values())).content
    data = StudyInput(rule_version_id=uuid4(), records=[])
    unknown = calculate(plan, data)["rules"][-1]
    assert unknown["gap_credits"] is None
    data.transcript_complete = True
    short = calculate(plan, data)["rules"][-1]
    assert short["gap_credits"] == "3" and not short["outstanding_courses"]
    data.records = [StudyRecord(course_code="000000", status="passed")]
    covered = calculate(plan, data)["rules"][-1]
    assert covered["gap_credits"] == "0" and not covered["outstanding_courses"]
