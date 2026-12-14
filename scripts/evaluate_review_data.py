"""Offline retrieval probes on real draft curricula; never approves or publishes them.

These probes are derived from extracted course rows, so they are diagnostic smoke checks,
not an independent gold set, a parser accuracy score, or an LLM quality evaluation.
"""

import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import load_settings
from app.modules.catalog.search import search
from app.modules.publications.models import SourceRelease
from app.modules.publications.rule_models import RuleVersion
from app.modules.publications.rules import RulesView
from app.modules.publications.service import digest_json


def main() -> None:
    engine = create_engine(load_settings().database_url.get_secret_value(), hide_parameters=True)
    rows, probes = [], []
    try:
        with Session(engine) as session:
            for version, source in session.execute(
                select(RuleVersion, SourceRelease).join(
                    SourceRelease, RuleVersion.source_release_id == SourceRelease.id
                )
            ):
                if source.scope["school"] != "华南农业大学":
                    continue
                assert digest_json(version.payload) == version.content_sha256
                content = RulesView.model_validate(version.payload)
                indices = sorted({int(i * (len(content.courses) - 1) / 5) for i in range(6)})
                passed = 0
                for index in indices:
                    course = content.courses[index].course
                    hits = search(source, course.code + " " + course.name, 5)
                    matched = any(
                        course.code in h["text"] and course.name in h["text"] for h in hits
                    )
                    passed += matched
                    probes.append(
                        dict(
                            major=source.scope["major"],
                            query=course.code + " " + course.name,
                            expected_source=str(source.id),
                            matched=matched,
                            evidence_ids=[h["id"] for h in hits],
                        )
                    )
                    assert all(h["source_release_id"] == str(source.id) for h in hits)
                rows.append(
                    dict(
                        major=source.scope["major"],
                        status=version.review_status,
                        course_rows=len(content.courses),
                        minimum_credits=str(content.minimum_credits),
                        probes=len(indices),
                        matched_at_5=passed,
                    )
                )
    finally:
        engine.dispose()
    assert len(rows) == 8 and sum(r["course_rows"] for r in rows) == 768
    assert all(r["status"] == "pending" for r in rows), (
        "Official plans should remain pending in this delivery"
    )
    result = dict(
        run_at_utc=datetime.now(UTC).isoformat(),
        sources=rows,
        probes=sum(r["probes"] for r in rows),
        matched_at_5=sum(r["matched_at_5"] for r in rows),
        source_scope_checks_passed=True,
        approvals_changed=False,
        model_calls=0,
        independent_quality_evaluation=False,
        limitations=[
            "Queries derived from draft course rows",
            "Exact code/name lookup probes only",
            "Does not evaluate paraphrases, relevance labels, parser accuracy or generated answers",
        ],
    )
    folder = Path(".local/delivery")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "real-data-retrieval-probes.json").write_text(
        json.dumps(probes, ensure_ascii=False, indent=2), encoding="utf8"
    )
    (folder / "real-data-evaluation.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
