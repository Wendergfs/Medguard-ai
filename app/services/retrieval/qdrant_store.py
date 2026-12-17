from __future__ import annotations

import os
from functools import lru_cache

DEFAULT_COLLECTION = "medguard_evidence_bge_small_v1"
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


class QdrantUnavailableError(RuntimeError):
    """Raised when the configured Qdrant collection cannot be queried."""


def qdrant_settings() -> tuple[str | None, str, str]:
    return (
        os.getenv("QDRANT_URL"),
        os.getenv("QDRANT_COLLECTION", DEFAULT_COLLECTION),
        os.getenv("QDRANT_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
    )


@lru_cache(maxsize=4)
def _client_for(url: str, api_key: str | None):
    from qdrant_client import QdrantClient

    return QdrantClient(url=url, api_key=api_key or None, timeout=10)


def search_passages(
    query: str,
    medication_rxcui_groups: list[set[str]],
    match_all_medications: bool,
    limit: int,
) -> tuple[list[tuple[int, float]], str]:
    """Return passage IDs and best chunk scores, deduplicated by passage."""
    url, collection, model_name = qdrant_settings()
    if not url:
        return [], "not_configured"

    from qdrant_client import models

    client = _client_for(url, os.getenv("QDRANT_API_KEY"))
    if not client.collection_exists(collection_name=collection):
        return [], "not_indexed"

    if match_all_medications:
        groups = medication_rxcui_groups
    else:
        groups = [
            set().union(*medication_rxcui_groups) if medication_rxcui_groups else set()
        ]

    conditions = [
        models.FieldCondition(
            key="matched_rxcuis",
            match=models.MatchAny(any=sorted(group)),
        )
        for group in groups
        if group
    ]
    if not conditions:
        return [], "no_resolved_medications"

    result = client.query_points(
        collection_name=collection,
        query=models.Document(text=query, model=model_name),
        query_filter=models.Filter(must=conditions),
        limit=min(limit * 20, 200),
        with_payload=["evidence_passage_id"],
        with_vectors=False,
    )

    # Several text chunks can belong to the same source passage. Retain the
    # best-ranked chunk for each passage before reciprocal-rank fusion.
    passage_scores: dict[int, float] = {}
    for point in result.points:
        payload = point.payload or {}
        passage_id = payload.get("evidence_passage_id")
        if passage_id is None:
            continue
        passage_id = int(passage_id)
        passage_scores[passage_id] = max(
            passage_scores.get(passage_id, float("-inf")),
            float(point.score),
        )

    ranked_passages = sorted(
        passage_scores.items(),
        key=lambda item: item[1],
        reverse=True,
    )[:limit]
    return ranked_passages, "ready"
