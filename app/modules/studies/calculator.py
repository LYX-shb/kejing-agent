from collections import defaultdict
from decimal import Decimal

from app.modules.publications.rules import RulesView
from app.modules.studies.schemas import StudyInput


def calculate(plan: RulesView, data: StudyInput) -> dict:
    by_code = defaultdict(list)
    records = defaultdict(list)
    for entry in plan.courses:
        by_code[entry.course.code].append(entry)
    for record in data.records:
        records[record.course_code].append(record)
    passed, failures, uncertain = set(), set(), set()
    diagnostics = []
    for code, values in records.items():
        candidates = by_code.get(code, [])
        if len(candidates) != 1:
            uncertain.update(entry.id for entry in candidates)
            diagnostics.append(dict(code=code, reason="课程号不在方案中或存在多条定义，无法认定"))
            continue
        entry = candidates[0]
        statuses = {v.status for v in values}
        if len(statuses) != 1:
            uncertain.add(entry.id)
            diagnostics.append(dict(code=code, reason="多条记录的修读状态不同，需确认重修认定"))
            continue
        if any(
            v.claimed_credits is not None and v.claimed_credits != entry.course.credits
            for v in values
        ):
            uncertain.add(entry.id)
            diagnostics.append(dict(code=code, reason="记录学分与本方案不同，暂不计入"))
            continue
        status = next(iter(statuses))
        if status == "passed":
            passed.add(entry.id)
        elif status == "failed":
            failures.add(entry.id)
        else:
            uncertain.add(entry.id)
        if len(values) > 1:
            diagnostics.append(dict(code=code, reason="同状态重复记录仅计一次"))
    course_map = {c.id: c.course for c in plan.courses}
    total = sum((course_map[i].credits for i in passed), Decimal(0))
    results = {}
    # Children precede parents regardless of textual layout.
    for rule in sorted(plan.rules, key=lambda r: -len(r.path)):
        credited = sum((course_map[i].credits for i in set(rule.course_ids) & passed), Decimal(0))
        missing = [i for i in rule.course_ids if i not in passed]
        reasons = list(rule.pending)
        state = "unknown"
        if rule.child_ids:
            children = [results[i] for i in rule.child_ids if i in results]
            credited = sum((Decimal(c["credited_credits"]) for c in children), Decimal(0))
            if len(children) != len(rule.child_ids) or not children:
                reasons.append("子规则不完整")
            elif all(c["state"] in {"covered", "optional"} for c in children):
                state = "covered"
            elif any(c["state"] == "not_covered" for c in children):
                state = "not_covered"
        elif rule.kind == "optional":
            state = "optional"
        elif rule.kind == "all_courses":
            if not missing:
                state = "covered"
            elif any(i in failures for i in missing):
                state = "not_covered"
            elif data.transcript_complete and not any(i in uncertain for i in missing):
                state = "not_covered"
        elif rule.kind == "minimum_credits" and rule.required_credits is not None:
            if credited >= rule.required_credits:
                state = "covered"
            elif data.transcript_complete and not any(i in uncertain for i in missing):
                state = "not_covered"
        if reasons or plan.blocking_issues:
            state = "unknown"
        # A credit threshold does not make every remaining elective compulsory.
        gap = None
        outstanding = []
        if (
            state in {"covered", "not_covered"}
            and rule.required_credits is not None
            and not rule.child_ids
        ):
            if state == "covered":
                gap = "0"
            elif data.transcript_complete and not uncertain.intersection(missing):
                gap = str(max(Decimal(0), rule.required_credits - credited))
        if rule.kind == "all_courses" and not reasons and not plan.blocking_issues:
            for identifier in missing:
                c = course_map[identifier]
                known = identifier in failures or (
                    data.transcript_complete and identifier not in uncertain
                )
                outstanding.append(
                    dict(
                        code=c.code,
                        name=c.name,
                        credits=str(c.credits),
                        academic_year=c.academic_year,
                        semester=c.semester,
                        locator=c.locator,
                        status="not_covered" if known else "unknown",
                    )
                )
        results[rule.id] = dict(
            kind=rule.kind,
            gap_credits=gap,
            outstanding_courses=outstanding,
            rule_id=rule.id,
            path=rule.path,
            locator=rule.locator,
            state=state,
            credited_credits=str(credited),
            required_credits=str(rule.required_credits)
            if rule.required_credits is not None
            else None,
            missing_course_ids=missing,
            reasons=reasons,
        )
    return dict(
        rule_version_id=str(data.rule_version_id),
        source_release_id=str(plan.release_id),
        source_manifest_sha256=plan.manifest_sha256,
        scope=plan.scope.model_dump(),
        overall="unknown",
        official_graduation_decision=False,
        covered_course_ids=sorted(passed),
        credited_unique_total=str(total),
        input_rows=len(data.records),
        unique_input_codes=len(records),
        transcript_complete=data.transcript_complete,
        rules=[results[r.id] for r in plan.rules],
        diagnostics=diagnostics,
        limitations=plan.pending + ["结论仅覆盖本次明确记录与已建模规则，未知毕业条件保持未知"],
    )
