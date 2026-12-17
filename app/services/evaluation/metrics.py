"""Binary relevance metrics adapted from Rayen 76b073d."""

import math
from dataclasses import dataclass
from typing import Literal


def prepare(retrieved, expected, k):
    if k < 1 or not expected:
        raise ValueError("Require positive depth and nonempty relevance")
    return list(dict.fromkeys(retrieved)), list(dict.fromkeys(expected))


def hit_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    retrieved, expected = prepare(retrieved, expected, k)
    return float(any(item in retrieved[:k] for item in expected))


def recall_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    retrieved, expected = prepare(retrieved, expected, k)
    hits = sum(1 for item in expected if item in retrieved[:k])
    return hits / len(expected)


def precision_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    retrieved, expected = prepare(retrieved, expected, k)
    if not retrieved[:k]:
        return 0.0
    hits = sum(1 for item in retrieved[:k] if item in expected)
    return hits / k


def reciprocal_rank(retrieved: list[str], expected: list[str]) -> float:
    retrieved, expected = prepare(retrieved, expected, 1)
    for rank, item in enumerate(retrieved, start=1):
        if item in expected:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(retrieved: list[str], expected: list[str], k: int = 10) -> float:
    retrieved, expected = prepare(retrieved, expected, k)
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


@dataclass(frozen=True)
class Case:
    retrieved: list[str]
    relevant: list[str]
    abstained: bool
    level: Literal["passage", "document"]


def evaluate(
    cases: list[Case], *, source: str, ks=(1, 3, 5, 10), depth: int | None = None
):
    """Macro means on answerable cases. Order is first occurrence of each ID."""
    if not cases or len({x.level for x in cases}) != 1 or not source.strip():
        raise ValueError("Supply one evaluation level and explicit source")
    if not ks or min(ks) < 1 or (depth is not None and depth < max(ks)):
        raise ValueError("Invalid evaluation depth")
    pos = [c for c in cases if c.relevant]
    neg = [c for c in cases if not c.relevant]
    scores = {}
    if pos:
        for k in ks:
            for name, fn in (
                ("Recall", recall_at_k),
                ("Precision", precision_at_k),
                ("Hit", hit_at_k),
                ("nDCG", ndcg_at_k),
            ):
                scores[f"{name}@{k}"] = mean(
                    [fn(c.retrieved, c.relevant, k) for c in pos]
                )
        scores["MRR" if depth is None else f"MRR@{depth}"] = mean(
            [
                reciprocal_rank(list(dict.fromkeys(c.retrieved))[:depth], c.relevant)
                for c in pos
            ]
        )
    return dict(
        source=source,
        level=cases[0].level,
        positives=len(pos),
        metrics=scores,
        negative_controls=len(neg),
        negative_empty_rate=mean([float(not c.retrieved) for c in neg])
        if neg
        else None,
        negative_abstention_rate=mean([float(c.abstained) for c in neg])
        if neg
        else None,
        positive_abstention_rate=mean([float(c.abstained) for c in pos])
        if pos
        else None,
    )
