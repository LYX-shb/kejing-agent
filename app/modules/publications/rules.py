"""Draft requirements derived from a pinned source. No personal credit recognition."""

import hashlib
import json
import re
from collections import Counter
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.modules.imports.schemas import PlanScope
from app.modules.publications.plan_review import CourseRow, PlanReview

RULES_REVISION = "plan-rules-v1"


class Rule(BaseModel):
    id: str
    path: list[str]
    locator: str
    evidence: str
    notes: list[str]
    note_locators: list[str]
    kind: Literal["rollup", "all_courses", "minimum_credits", "optional", "unresolved"]
    required_credits: Decimal | None
    offered_credits: Decimal
    course_ids: list[str]
    child_ids: list[str]
    pending: list[str]


class ScopedCourse(BaseModel):
    id: str
    course: CourseRow


class RulesView(BaseModel):
    release_id: UUID
    manifest_sha256: str
    scope: PlanScope
    rules_revision: str = RULES_REVISION
    course_rules_verified: Literal[False] = False
    ready_for_student_progress: Literal[False] = False
    minimum_credits: Decimal
    minimum_locator: str
    courses: list[ScopedCourse]
    rules: list[Rule]
    blocking_issues: list[str]
    pending: list[str]


def identity(release_id: UUID, locator: str) -> str:
    return hashlib.sha256(f"{release_id}/{locator}".encode()).hexdigest()


def build_rules(release_id: UUID, manifest: str, scope: PlanScope, plan: PlanReview) -> RulesView:
    courses = [ScopedCourse(id=identity(release_id, c.locator), course=c) for c in plan.courses]
    blocking = list(plan.issues)
    paths = Counter(tuple(r.path) for r in plan.requirements)
    if any(count != 1 for count in paths.values()):
        blocking.append("章节路径重复，不能唯一确定课程分组")
    if len({c.id for c in courses}) != len(courses):
        blocking.append("原文课程定位重复")
    if len({r.locator for r in plan.requirements}) != len(plan.requirements):
        blocking.append("原文要求定位重复")

    rules = []
    for req in plan.requirements:
        children = [r for r in plan.requirements if r.path[:-1] == req.path]
        direct = [c for c in courses if c.course.path == req.path]
        total = sum((c.course.credits for c in direct), Decimal(0))
        pending = []
        kind = "unresolved"
        if children:
            kind = "rollup"
            if direct:
                blocking.append(f"{req.locator} 上级汇总项同时挂有课程，需核对归属")
        elif req.credits is None:
            pending.append("原文未给出本节学分要求")
        elif req.credits == 0:
            kind = "optional"
        elif not direct:
            pending.append("本节要求未列出完整候选课程")
        elif (
            req.path[-1] in {"通识必修", "专业基础", "专业核心", "实验教学", "实践教学"}
            and all(c.course.nature in {"必修", "实践"} for c in direct)
        ) or re.fullmatch(r"(?:20[0-9]{2})?必选模块(?:，[0-9.]+学分)?", req.path[-1]):
            kind = "all_courses"
            if total != req.credits:
                blocking.append(f"{req.locator} 必修或必选课程合计与要求不符")
        elif len(req.path) == 3 and req.path[1] == "专业模块课":
            kind = "minimum_credits"
        else:
            pending.append("本节选课方式需要进一步核对")

        if req.credits is not None and not children and direct and total < req.credits:
            blocking.append(f"{req.locator} 候选学分不足")
        if "对应" in req.text or "配套" in req.text:
            pending.append("保留理论与实践对应要求，课程配对及计入条件尚待核实")
        if any("跨门类" in s for s in [req.text, *req.notes]):
            pending.append("跨门类的可选范围与认定依据尚待核实")
        if req.notes:
            pending.append("附加说明及课程归属代码保留，尚未转为可执行规则")

        rules.append(
            Rule(
                id=identity(release_id, req.locator),
                path=req.path,
                locator=req.locator,
                evidence=req.text,
                notes=req.notes,
                note_locators=req.note_locators,
                kind=kind,
                required_credits=req.credits,
                offered_credits=total,
                course_ids=[c.id for c in direct],
                child_ids=[identity(release_id, r.locator) for r in children],
                pending=pending,
            )
        )
    return RulesView(
        release_id=release_id,
        manifest_sha256=manifest,
        scope=scope,
        minimum_credits=plan.minimum_credits,
        minimum_locator=plan.minimum_locator,
        courses=courses,
        rules=rules,
        blocking_issues=sorted(set(blocking)),
        pending=[
            "草稿尚未进行规则人工审批",
            "课程互认、跨组计分与重修规则尚待核实",
            "理论实践配套不可由相似课程名或分组序号自动推断",
            "执行计划之外的毕业条件尚待核实",
        ],
    )


def canonical_rules_digest(view: RulesView) -> str:
    return hashlib.sha256(
        json.dumps(
            view.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()
