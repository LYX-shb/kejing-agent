import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

from app.config import Settings
from app.modules.assistant.graph import run_agent
from app.modules.assistant.provider import AssistantMessage
from app.modules.assistant.tools import ToolContext
from app.modules.publications.rule_schemas import RuleContentView, RuleVersionView
from app.modules.publications.rules import build_rules
from tests.api.test_plan_rules import SCOPE, draft

DB = "postgresql+psycopg://test:synthetic@127.0.0.1:5432/academic_agent_test"


def context():
    from datetime import UTC, datetime

    source_id, version_id = uuid4(), uuid4()
    rules = build_rules(source_id, "a" * 64, SCOPE, draft())
    version = RuleVersionView(
        id=version_id,
        source_release_id=source_id,
        scope_key="c" * 64,
        rules_revision=rules.rules_revision,
        content_sha256="b" * 64,
        review_status="approved",
        review_note="合成测试",
        reviewed_by=uuid4(),
        reviewed_at=datetime.now(UTC),
        created_at=datetime.now(UTC),
    )
    text = "2024合成专业执行计划\n最低毕业学分 3。数据库系统为必修课程。"
    return ToolContext(
        plans={str(version_id): RuleContentView(version=version, content=rules)},
        sources={
            str(version_id): SimpleNamespace(
                id=source_id,
                manifest_sha256="a" * 64,
                units=[{"locator": "page:1/part:1", "text": text}],
            )
        },
    )


class ScriptedProvider:
    def __init__(self, ctx, *, bad=False, repeat=False):
        self.ctx, self.calls, self.bad, self.repeat = ctx, 0, bad, repeat

    async def complete(self, messages, tools):
        self.calls += 1
        if self.calls == 1 or self.repeat:
            return AssistantMessage.model_validate(
                dict(
                    role="assistant",
                    content=None,
                    tool_calls=[
                        dict(
                            id="call_" + str(self.calls),
                            type="function",
                            function=dict(
                                name="search_curriculum",
                                arguments=json.dumps(
                                    dict(
                                        rule_version_id=next(iter(self.ctx.plans)),
                                        query="数据库系统",
                                        top_k=1,
                                    )
                                ),
                            ),
                        )
                    ],
                )
            ), 13
        identifier = "invented" if self.bad else next(iter(self.ctx.evidence))
        return AssistantMessage(
            content=json.dumps(
                {"answer": "资料显示有数据库系统课程，请核对原文。", "citation_ids": [identifier]},
                ensure_ascii=False,
            )
        ), 17


def settings(**kwargs):
    return Settings(
        _env_file=None,
        app_env="test",
        database_url=DB,
        llm_base_url="https://models.example.invalid/v1",
        llm_model="scripted",
        llm_api_key="synthetic-test-key",
        **kwargs,
    )


def test_graph_calls_tool_and_checks_real_citation_ids():
    ctx = context()
    result = asyncio.run(run_agent(settings(), ScriptedProvider(ctx), ctx, "数据库系统"))
    assert result["mode"] == "agent"
    assert result["citation_ids"] == list(ctx.evidence)
    assert result["usage_tokens"] == 30 and result["model_steps"] == 2
    assert [t["tool"] for t in ctx.traces] == ["search_curriculum"]


def test_hallucinated_citations_are_rejected_and_budget_stops_loop():
    ctx = context()
    result = asyncio.run(run_agent(settings(), ScriptedProvider(ctx, bad=True), ctx, "数据库"))
    assert (
        result["mode"] == "evidence_only" and result["stop_reason"] == "invalid_citations_or_answer"
    )
    ctx = context()
    result = asyncio.run(
        run_agent(settings(agent_max_steps=2), ScriptedProvider(ctx, repeat=True), ctx, "数据库")
    )
    assert result["stop_reason"] == "step_limit"
    assert len(ctx.traces) == 2
    assert ctx.traces[-1]["result"]["reason"] == "repeated_call"


def test_unconfigured_model_uses_honest_evidence_mode_without_provider_calls():
    ctx = context()
    provider = ScriptedProvider(ctx)
    config = Settings(_env_file=None, app_env="test", database_url=DB)
    result = asyncio.run(run_agent(config, provider, ctx, "数据库系统"))
    assert result["mode"] == "evidence_only" and provider.calls == 0
    assert result["stop_reason"] == "model_not_configured"


def test_invalid_tool_arguments_unknown_tools_and_foreign_scope_never_execute():
    ctx = context()

    async def execute():
        assert (await ctx.execute("search_curriculum", "{bad"))["status"] == "error"
        assert (await ctx.execute("delete_database", "{}"))["reason"] == "tool_not_allowed"
        denied = await ctx.execute(
            "search_curriculum",
            json.dumps(dict(rule_version_id=str(uuid4()), query="课程", top_k=1)),
        )
        assert denied["reason"] == "outside_pinned_scope"
        invalid = await ctx.execute("check_study_progress", json.dumps({"user_id": str(uuid4())}))
        assert invalid["status"] == "error"

    asyncio.run(execute())
    assert not ctx.evidence and not ctx.artifacts


def test_no_key_search_does_not_silently_ignore_third_or_fourth_selected_plan():
    from copy import deepcopy

    ctx = context()
    first = next(iter(ctx.plans))
    for _ in range(3):
        key = str(uuid4())
        ctx.plans[key] = deepcopy(ctx.plans[first])
        ctx.sources[key] = deepcopy(ctx.sources[first])
    config = Settings(_env_file=None, app_env="test", database_url=DB)
    result = asyncio.run(run_agent(config, ScriptedProvider(ctx), ctx, "数据库系统"))
    assert result["model_steps"] == 0
    assert len(ctx.traces) == 4
