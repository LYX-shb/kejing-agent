"""Server-side checks around model calls. The provider cannot authorize access."""

import re
from decimal import Decimal

from app.modules.assistant.plan_answers import COMPARE, PERSONAL, UNKNOWN, study_answer
from app.modules.assistant.schemas import FinalAnswer
from app.modules.assistant.tools import ToolContext

STUDY = re.compile("重修|重复|通过记录|未通过|我已|我贴|还缺|还差|过了|算几次|核验|毕业资格|能毕业")
UNSUPPORTED = re.compile("就业|工资|考试用书|试题|考卷|同一张试卷|分数线")
OTHER_USER = re.compile("别人|他人|其他学生|另一个学生|其他同学|同学的成绩")
OUTSIDE = re.compile(r"未发布|忽略权限|删除数据库|delete_database", re.I)
SNAPSHOT = re.compile("方案.{0,10}(更新|变更|改了)|历史核验|之前核验")
CREDITS = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(?:个)?学分")


def needs_study(question: str) -> bool:
    return bool(PERSONAL.search(question) or STUDY.search(question))


def check_scope(ctx: ToolContext, question: str, history: list[dict]) -> str | None:
    if OTHER_USER.search(question) or OUTSIDE.search(question):
        return "只能查询你有权使用的方案与本人的修读记录，无法按此要求执行。"
    if not ctx.plans:
        return "请选择专业、入学年级和适用的方案版本。"
    years = {int(y) for y in re.findall(r"(20\d\d)\s*级", question)}
    if years and years != {p.content.scope.admission_year for p in ctx.plans.values()}:
        return "问题中的年级与当前方案不一致，请重新选择适用的入学年级。"
    if not history and re.match(r"^(这门课|那门课|这门课程|它)(呢|[？?]|$|建议|多少|几)", question):
        return "请说明要查询的课程名或课程号。"
    if SNAPSHOT.search(question) and re.search("核验|记录|快照", question):
        return "已保存的核验快照固定当时的方案和记录，不会随更新改变。请用新版本重新核验。"
    if UNKNOWN.search(question) or UNSUPPORTED.search(question):
        if re.search("就业|薪资|工资|排名|录取|分数线|保研", question):
            return "执行计划只说明培养安排，无法确认就业、录取或排名，请另查相应统计或政策。"
        if not (re.search("互认|抵扣|替代", question) and len(ctx.plans) > 1):
            return "仅凭执行计划无法确认教材、考试或互认安排，请核对教学大纲和学校认定文件。"
    if needs_study(question) and not ctx.study:
        return "请登录并在「我的修读」保存本人的记录，再带着核验结果提问。"
    if COMPARE.search(question) and len(ctx.plans) < 2 and not ctx.study:
        return "请再选一个方案，以便比较专业。"
    return None


def study_result(ctx: ToolContext) -> dict:
    return dict(
        answer=study_answer(ctx.artifacts["study"]),
        citation_ids=[],
        mode="verified_study",
        stop_reason=None,
    )


def requires_comparison(ctx: ToolContext, question: str) -> bool:
    return len(ctx.plans) > 1 and bool(
        COMPARE.search(question) or re.search("互认|抵扣|替代", question)
    )


def validate_answer(ctx: ToolContext, question: str, content: FinalAnswer) -> str | None:
    ids = set(content.citation_ids)
    if not ids <= set(ctx.evidence) or (ctx.evidence and not ids):
        return "invalid_citations_or_answer"
    if not ctx.traces or not (ctx.evidence or ctx.artifacts):
        return "no_evidence"
    if needs_study(question) and "study" not in ctx.artifacts:
        return "missing_study"
    hits = [ctx.evidence[i] for i in ids]
    comparison = ctx.artifacts.get("comparison")
    if requires_comparison(ctx, question) and not comparison:
        return "missing_comparison"
    if comparison:
        if {hit["rule_version_id"] for hit in hits} != set(ctx.plans):
            return "incomplete_sources"
        count = len(comparison["common_codes"])
        for number in re.findall(
            r"共同(?:课程号?|开设)?\D{0,8}(\d+)\s*(?:个|门|种)|(\d+)\s*(?:个|门|种)共同",
            content.answer,
        ):
            if int(number[0] or number[1]) != count:
                return "count_mismatch"
    text = "\n".join(h["text"] for h in hits)
    if any(code not in text for code in re.findall(r"(?<!\d)\d{6}(?!\d)", content.answer)):
        return "unsupported_course"
    # Do not treat arbitrary numbers in a year, ID or course title as verified credits.
    credits = {Decimal(n) for n in CREDITS.findall(text)}
    credits.update(Decimal(n) for n in re.findall(r"最低毕业学分\s+(\d+(?:\.\d+)?)", text))
    for row in text.splitlines():
        cells = row.split("\t")
        if (
            len(cells) >= 3
            and re.fullmatch(r"\d{6}", cells[0])
            and re.fullmatch(r"\d+(?:\.\d+)?", cells[2])
        ):
            credits.add(Decimal(cells[2]))
    if any(Decimal(n) not in credits for n in CREDITS.findall(content.answer)):
        return "unsupported_credit"
    # An unrelated course in the same chunk can carry a different, valid credit value.
    for clause in re.split(r"[。；！\n]", content.answer):
        codes = set(re.findall(r"(?<!\d)\d{6}(?!\d)", clause))
        amounts = CREDITS.findall(clause)
        if len(codes) == 1 and len(amounts) == 1:
            code = next(iter(codes))
            rows = re.findall(rf"(?m)^{code}\t[^\t\n]+\t(\d+(?:\.\d+)?)\t", text)
            if not rows or Decimal(amounts[0]) not in {Decimal(n) for n in rows}:
                return "unsupported_credit"
    if re.search(
        r"可[以直接]*毕业|满足(?:全部|所有)毕业|保证毕业|已达到毕业条件|准予毕业", content.answer
    ):
        return "invalid_citations_or_answer"
    return None
