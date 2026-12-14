import hashlib
import math
import re
from collections import Counter

from app.modules.publications.models import SourceRelease

STOP = {"什么", "多少", "怎么", "如何", "是否", "可以", "请问", "这个", "我们", "我的", "需要"}


def tokens(text: str) -> list[str]:
    result = re.findall(r"[a-z0-9]+", text.lower())
    for block in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(block) == 1:
            continue
        result.extend(
            block[i : i + 2] for i in range(len(block) - 1) if block[i : i + 2] not in STOP
        )
    return result


def chunks(source: SourceRelease) -> list[dict]:
    output = []
    for unit in source.units:
        text = unit["text"]
        # Bound text while preserving each original page/part. No cross-source overlap.
        for offset in range(0, len(text), 550):
            part = text[offset : offset + 700]
            location = unit["locator"] + f"/chars:{offset}-{offset + len(part)}"
            identifier = hashlib.sha256(f"{source.id}/{location}/{part}".encode()).hexdigest()[:24]
            output.append(
                dict(
                    id=identifier,
                    source_release_id=str(source.id),
                    locator=location,
                    text=part,
                    source_manifest_sha256=source.manifest_sha256,
                )
            )
    return output


def search(source: SourceRelease, query: str, top_k: int) -> list[dict]:
    documents = chunks(source)
    counters = [Counter(tokens(d["text"])) for d in documents]
    terms = set(tokens(query))
    average = sum(sum(c.values()) for c in counters) / max(len(counters), 1)
    frequencies = {t: sum(t in c for c in counters) for t in terms}
    scored = []
    for document, counter in zip(documents, counters, strict=True):
        score = 0.0
        length = sum(counter.values())
        for term in terms:
            freq = counter[term]
            if not freq:
                continue
            inv = math.log(
                1 + (len(documents) - frequencies[term] + 0.5) / (frequencies[term] + 0.5)
            )
            score += inv * freq * 2.2 / (freq + 1.2 * (0.25 + 0.75 * length / max(average, 1)))
        if score > 0:
            scored.append({**document, "score": round(score, 6)})
    return sorted(scored, key=lambda d: (-d["score"], d["id"]))[:top_k]
