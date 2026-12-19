import copy
import json
import time
from dataclasses import dataclass, field
from types import SimpleNamespace

from pydantic import ValidationError

from app.modules.assistant.schemas import CompareArgs, EmptyArgs, SearchArgs
from app.modules.catalog.comparison import compare_plans
from app.modules.catalog.search import search
from app.modules.publications.rule_schemas import RuleContentView


@dataclass
class ToolContext:
    plans: dict[str, RuleContentView]
    sources: dict[str, SimpleNamespace]
    study: dict | None = None
    evidence: dict[str, dict] = field(default_factory=dict)
    traces: list[dict] = field(default_factory=list)
    artifacts: dict = field(default_factory=dict)
    seen: set[str] = field(default_factory=set)

    def schemas(self) -> list[dict]:
        allowed = list(self.plans)
        search_schema = SearchArgs.model_json_schema()
        search_schema["properties"]["rule_version_id"] = {"type": "string", "enum": allowed}
        comparison = CompareArgs.model_json_schema()
        comparison["properties"]["rule_version_ids"]["items"] = {"type": "string", "enum": allowed}
        return [
            dict(
                type="function",
                function=dict(
                    name="search_curriculum",
                    description="检索已固定培养方案原文，返回引用证据。",
                    parameters=search_schema,
                ),
            ),
            dict(
                type="function",
                function=dict(
                    name="compare_programs",
                    description="比较指定方案的完整课程，返回数量与差异。",
                    parameters=comparison,
                ),
            ),
            dict(
                type="function",
                function=dict(
                    name="check_study_progress",
                    description="查看当前用户已授权修读快照，缺记录时补问。",
                    parameters=EmptyArgs.model_json_schema(),
                ),
            ),
        ]

    async def execute(self, name: str, arguments: str) -> dict:
        started = time.perf_counter()
        result = {"status": "error", "reason": "invalid_arguments"}
        parsed_arguments = {}
        try:
            value = json.loads(arguments)
            if isinstance(value, dict):
                parsed_arguments = value
            fingerprint = json.dumps([name, value], sort_keys=True, ensure_ascii=False)
            if fingerprint in self.seen:
                result = {
                    "status": "error",
                    "reason": "repeated_call",
                    "hint": "使用已有反馈或补问",
                }
            else:
                self.seen.add(fingerprint)
                result = self._execute(name, value)
        except (ValueError, ValidationError, TypeError):
            pass
        self.traces.append(
            dict(
                tool=name,
                arguments=parsed_arguments,
                status=result["status"],
                duration_ms=round((time.perf_counter() - started) * 1000, 2),
                result=copy.deepcopy(result),
            )
        )
        return result

    def _execute(self, name: str, value: dict) -> dict:
        if name == "search_curriculum":
            args = SearchArgs.model_validate(value)
            key = str(args.rule_version_id)
            if key not in self.plans:
                return {"status": "error", "reason": "outside_pinned_scope"}
            hits = search(self.sources[key], args.query, args.top_k)
            for hit in hits:
                hit["rule_version_id"] = key
                self.evidence[hit["id"]] = hit
            return dict(status="ok" if hits else "no_evidence", evidence=hits)
        if name == "compare_programs":
            args = CompareArgs.model_validate(value)
            keys = list(map(str, args.rule_version_ids))
            if len(set(keys)) != len(keys) or not set(keys) <= set(self.plans):
                return {"status": "error", "reason": "outside_pinned_scope"}
            full = compare_plans([self.plans[k] for k in keys])
            self.artifacts["comparison"] = full
            for key in keys:
                hits = search(self.sources[key], "最低毕业学分 通识教育 专业教育 实践教育", 1)
                for hit in hits:
                    hit["rule_version_id"] = key
                    self.evidence[hit["id"]] = hit
            return dict(
                status="ok",
                plans=[
                    {**p, "requirements": [r for r in p["requirements"] if len(r["path"]) == 1]}
                    for p in full["plans"]
                ],
                common_code_count=len(full["common_codes"]),
                common_codes=full["common_codes"][:50],
                same_code_differences=dict(list(full["same_code_differences"].items())[:12]),
                same_name_different_codes=dict(
                    list(full["same_name_different_codes"].items())[:12]
                ),
                evidence_ids=list(self.evidence),
                limitations=full["limitations"],
            )
        if name == "check_study_progress":
            EmptyArgs.model_validate(value)
            if self.study is None:
                return {"status": "needs_info", "reason": "no_authorized_study_snapshot"}
            self.artifacts["study"] = self.study
            return dict(
                status="ok",
                overall=self.study["overall"],
                credited_unique_total=self.study["credited_unique_total"],
                covered_rule_count=sum(r["state"] == "covered" for r in self.study["rules"]),
                unknown_rule_count=sum(r["state"] == "unknown" for r in self.study["rules"]),
                limitations=self.study["limitations"],
                official_graduation_decision=False,
            )
        return {"status": "error", "reason": "tool_not_allowed"}
