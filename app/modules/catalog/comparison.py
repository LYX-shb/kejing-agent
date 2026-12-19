from collections import defaultdict

from app.modules.publications.rule_schemas import RuleContentView


def compare_plans(plans: list[RuleContentView]) -> dict:
    by_code, by_name = defaultdict(list), defaultdict(list)
    summaries = []
    for plan in plans:
        summaries.append(
            dict(
                rule_version_id=str(plan.version.id),
                scope=plan.content.scope.model_dump(),
                minimum_credits=str(plan.content.minimum_credits),
                course_rows=len(plan.content.courses),
                minimum_locator=plan.content.minimum_locator,
                requirements=[
                    r.model_dump(
                        mode="json",
                        include={
                            "path",
                            "locator",
                            "required_credits",
                            "kind",
                            "pending",
                            "evidence",
                            "notes",
                            "note_locators",
                        },
                    )
                    for r in plan.content.rules
                ],
                blocking_issues=plan.content.blocking_issues,
                review_status=plan.version.review_status,
                limitations=plan.content.pending,
            )
        )
        for entry in plan.content.courses:
            c = entry.course
            item = dict(
                rule_version_id=str(plan.version.id),
                course_id=entry.id,
                code=c.code,
                name=c.name,
                credits=str(c.credits),
                nature=c.nature,
                category=c.category,
                academic_year=c.academic_year,
                semester=c.semester,
                path=c.path,
                locator=c.locator,
            )
            by_code[c.code].append(item)
            by_name[c.name].append(item)
    all_ids = {str(p.version.id) for p in plans}
    common = sorted(
        code for code, rows in by_code.items() if {r["rule_version_id"] for r in rows} == all_ids
    )
    differences = {
        code: rows
        for code, rows in sorted(by_code.items())
        if len(
            {
                (
                    r["name"],
                    r["credits"],
                    r["nature"],
                    r["category"],
                    r["academic_year"],
                    r["semester"],
                )
                for r in rows
            }
        )
        > 1
    }
    same_names = {
        name: rows for name, rows in sorted(by_name.items()) if len({r["code"] for r in rows}) > 1
    }
    core_by_plan = {
        str(p.version.id): [
            entry.course for entry in p.content.courses if "专业核心" in entry.course.path
        ]
        for p in plans
    }
    for summary in summaries:
        key = summary["rule_version_id"]
        others = {
            course.code for k, entries in core_by_plan.items() if k != key for course in entries
        }
        summary["core_courses"] = [
            dict(
                name=c.name,
                code=c.code,
                locator=c.locator,
                credits=str(c.credits),
                only_core_here=c.code not in others,
            )
            for c in core_by_plan[key]
        ]
    return dict(
        plans=summaries,
        common_codes=common,
        all_courses=dict(sorted(by_code.items())),
        same_code_differences=differences,
        same_name_different_codes=same_names,
        shared_code_is_equivalence=False,
        limitations=[
            "课程号和名称相同不证明教材、考试或学分可互认",
            "开设课程总学分与最低修读要求分开，选修清单不能全算必修",
            "培养侧重推断需标为分析，教材和考试安排需要对应资料",
        ],
    )
