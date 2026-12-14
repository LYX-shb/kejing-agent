from decimal import Decimal
from uuid import uuid4

from app.modules.imports.schemas import PlanScope
from app.modules.publications.plan_review import CourseRow, PlanReview, Requirement
from app.modules.publications.rules import build_rules

SCOPE = PlanScope(
    school="合成学校",
    college="合成学院",
    major="合成专业",
    admission_year=2024,
    source_version="合成",
    source="合成测试",
)


def draft(*, name="任选模块", required="3", offered=("3", "3"), nature="选修", notes=None):
    path = ["专业教育", "专业模块课", name]
    reqs = [
        Requirement(path=["专业教育"], credits=required, locator="page:1/line:1", text="上级"),
        Requirement(path=path[:2], credits=required, locator="page:1/line:2", text="中级"),
        Requirement(
            path=path,
            credits=required,
            locator="page:1/line:3",
            text=name,
            notes=notes or [],
            note_locators=["page:1/line:4"] if notes else [],
        ),
    ]
    courses = [
        CourseRow(
            code=f"{i:06}",
            name="同名课",
            credits=credit,
            academic_year="2024-2025",
            semester=1,
            nature=nature,
            category="专业选修",
            path=path,
            locator=f"page:1/line:{i + 5}",
        )
        for i, credit in enumerate(offered)
    ]
    return PlanReview(
        title="合成",
        minimum_credits=required,
        minimum_locator="page:1/line:0",
        requirements=reqs,
        courses=courses,
        issues=[],
    )


def build(plan, release=None):
    return build_rules(release or uuid4(), "a" * 64, SCOPE, plan)


def test_rollups_reference_children_and_never_count_course_credits_again():
    result = build(draft())
    assert [r.kind for r in result.rules] == ["rollup", "rollup", "minimum_credits"]
    assert [len(r.course_ids) for r in result.rules] == [0, 0, 2]
    assert result.rules[-1].offered_credits == 6
    assert result.minimum_credits == 3
    assert result.rules[0].child_ids == [result.rules[1].id]
    assert result.rules[1].child_ids == [result.rules[2].id]
    assert result.blocking_issues == []
    assert result.course_rules_verified is result.ready_for_student_progress is False


def test_course_identity_keeps_same_name_rows_and_versions_separate():
    plan = draft()
    result = build(plan)
    assert len({c.id for c in result.courses}) == 2
    assert len({c.course.name for c in result.courses}) == 1
    assert {c.id for c in result.courses}.isdisjoint(c.id for c in build(plan).courses)
    changed = plan.model_copy(deep=True)
    changed.courses[0].credits = Decimal(2)
    assert result.courses[0].course.credits == 3


def test_required_module_checks_all_courses_instead_of_minimum():
    assert build(draft(name="2024必选模块", offered=("1", "2"))).rules[-1].kind == "all_courses"
    assert build(draft(name="2024必选模块")).blocking_issues
    assert build(draft(name="非必选模块")).rules[-1].kind == "minimum_credits"


def test_optional_zero_and_missing_catalog_are_explicit():
    optional = build(draft(name="国产软件模块，任选", required="0"))
    assert optional.rules[-1].kind == "optional"
    assert optional.rules[-1].required_credits == 0
    missing = build(draft(offered=()))
    assert missing.rules[-1].kind == "unresolved"
    assert missing.rules[-1].pending
    assert build(draft(offered=("2",))).blocking_issues


def test_pairing_and_external_notes_remain_pending_with_source_evidence():
    result = build(draft(name="对应理论课，跨门类模块", notes=["见课程归属"]))
    assert len(result.rules[-1].pending) == 3
    assert result.rules[-1].notes == ["见课程归属"]
    assert result.rules[-1].note_locators == ["page:1/line:4"]


def test_duplicate_locations_paths_and_prior_errors_block_rule_validation():
    plan = draft()
    plan.issues = ["合成原表错误"]
    plan.courses[1].locator = plan.courses[0].locator
    plan.requirements.append(plan.requirements[-1])
    result = build(plan)
    assert len(result.blocking_issues) >= 3
    assert "合成原表错误" in result.blocking_issues
