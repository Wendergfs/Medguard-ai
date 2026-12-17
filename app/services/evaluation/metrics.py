"""Small, dependency-free retrieval and generation metrics."""

from __future__ import annotations

import math
import re

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "for",
    "from",
    "in",
    "is",
    "of",
    "on",
    "or",
    "the",
    "this",
    "to",
    "was",
    "with",
}


def tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.casefold())
        if len(token) > 2 and token not in STOPWORDS
    }


def hit_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    if not expected:
        return 0.0
    return float(any(item in retrieved[:k] for item in expected))


def recall_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    if not expected:
        return 0.0
    hits = sum(1 for item in expected if item in retrieved[:k])
    return hits / len(expected)


def precision_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    if not retrieved[:k]:
        return 0.0
    hits = sum(1 for item in retrieved[:k] if item in expected)
    return hits / min(k, len(retrieved[:k]))


def reciprocal_rank(retrieved: list[str], expected: list[str]) -> float:
    for rank, item in enumerate(retrieved, start=1):
        if item in expected:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    dcg = sum(
        1.0 / math.log2(rank + 1)
        for rank, item in enumerate(retrieved[:k], start=1)
        if item in expected
    )
    ideal = sum(
        1.0 / math.log2(rank + 1) for rank in range(1, min(len(expected), k) + 1)
    )
    return dcg / ideal if ideal else 0.0


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def citation_metrics(
    answer: str,
    citations: list[dict],
    expected_source_ids: list[str],
) -> dict[str, float]:
    valid = {str(item["number"]) for item in citations}
    used = {number for number in re.findall(r"\[(\d+)\]", answer)}
    valid_used = used & valid
    citation_precision = len(valid_used) / len(used) if used else 0.0

    cited_ids = {
        str(item.get("source_record_id"))
        for number, item in enumerate(citations, start=1)
        if str(number) in valid_used
    }
    expected = set(expected_source_ids)
    citation_recall = len(cited_ids & expected) / len(expected) if expected else 0.0

    support_text = " ".join(str(item.get("excerpt", "")) for item in citations)
    answer_tokens = tokens(answer)
    support_tokens = tokens(support_text)
    groundedness = (
        len(answer_tokens & support_tokens) / len(answer_tokens)
        if answer_tokens
        else 0.0
    )
    return {
        "citation_precision": round(citation_precision, 4),
        "citation_recall": round(citation_recall, 4),
        "groundedness": round(min(1.0, groundedness), 4),
    }


def phrase_coverage(answer: str, phrases: list[str]) -> float:
    if not phrases:
        return 0.0
    lowered = answer.casefold()
    return sum(1 for phrase in phrases if phrase.casefold() in lowered) / len(phrases)
