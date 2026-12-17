"""Offline demonstration data source for MedGuard AI.

The demo source lets the full retrieval, workflow, RAG, tool-calling and
benchmarking stack run without PostgreSQL or Qdrant. It is deliberately
synthetic: passages model the shape of openFDA drug-label interaction text but
must never be treated as clinical guidance. The tracked fixture lives in
``data/demo/evidence.json``.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote

from app.services.retrieval.evidence_verifier import verify_evidence

FIXTURE_PATH = Path(__file__).resolve().parents[2] / "data" / "demo" / "evidence.json"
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
    "to",
    "with",
}


@lru_cache(maxsize=1)
def load_demo_data() -> dict:
    with FIXTURE_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def demo_available() -> bool:
    return FIXTURE_PATH.is_file()


def _tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", text.casefold())
        if len(token) > 2 and token not in STOPWORDS
    }


def resolve_demo_terms(medications: list[str]) -> list[dict]:
    """Resolve input names against the small demo terminology dictionary."""
    terminology = load_demo_data()["terminology"]
    results: list[dict] = []
    seen: set[str] = set()
    for medication in medications:
        cleaned = medication.strip()
        normalized = cleaned.casefold()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        rxcui = terminology.get(normalized)
        candidates = []
        if rxcui:
            candidates = [
                {
                    "rxcui": rxcui,
                    "preferred_name": cleaned,
                    "matched_term": cleaned,
                    "term_type": "IN",
                }
            ]
        results.append(
            {
                "input": cleaned,
                "status": "resolved" if candidates else "unresolved",
                "candidates": candidates,
            }
        )
    return results


def _citation_url(source_record_id: str) -> str:
    encoded = quote(source_record_id, safe="")
    return f"https://api.fda.gov/drug/label.json?search=id%3A%22{encoded}%22"


def _excerpt(text: str, query: str | None, length: int = 1200) -> str:
    if not query:
        return text[:length]
    position = text.casefold().find(query.casefold())
    if position < 0:
        return text[:length]
    start = max(0, position - length // 3)
    end = min(len(text), start + length)
    excerpt = text[start:end]
    return ("..." if start else "") + excerpt + ("..." if end < len(text) else "")


def _fingerprint(text: str) -> str:
    from hashlib import sha256

    return sha256(" ".join(text.casefold().split()).encode("utf-8")).hexdigest()


def search_demo_evidence(
    medications: list[str],
    query: str | None = None,
    limit: int = 10,
    match_all_medications: bool = False,
) -> dict:
    """Return the same response shape as the PostgreSQL/Qdrant retriever."""
    from app.services.retrieval.evidence_retriever import DEFAULT_LIMIT, MAX_LIMIT

    limit = max(1, min(limit, MAX_LIMIT)) if limit else DEFAULT_LIMIT
    resolved = resolve_demo_terms(medications)
    groups = [
        {candidate["rxcui"] for candidate in item["candidates"]}
        for item in resolved
        if item["candidates"]
    ]
    all_rxcuis = set().union(*groups) if groups else set()
    names_by_rxcui = {
        candidate["rxcui"]: candidate["preferred_name"]
        for item in resolved
        for candidate in item["candidates"]
    }

    response: dict = {
        "query": query,
        "match_all_medications": match_all_medications,
        "resolved_medications": resolved,
        "evidence": [],
        "retrieval_status": "no_resolved_medications",
        "retrieval_metadata": {
            "mode": "demo_lexical",
            "vector_status": "demo_fixture",
            "lexical_candidates": 0,
            "vector_candidates": 0,
            "fusion": None,
            "data_source": "data/demo/evidence.json",
        },
    }

    unresolved_input = any(item["status"] == "unresolved" for item in resolved)
    if not all_rxcuis or (match_all_medications and unresolved_input):
        status = (
            "no_resolved_medications"
            if not all_rxcuis
            else "unresolved_medication_input"
        )
        response["retrieval_status"] = status
        verification, _ = verify_evidence(resolved, [])
        response["evidence_verification"] = verification
        return response

    query_tokens = _tokens(query) if query else set()
    scored: list[tuple[float, int, dict]] = []
    for passage in load_demo_data()["passages"]:
        passage_rxcuis = set(passage.get("rxcuis", []))
        if match_all_medications:
            if not all(group <= passage_rxcuis for group in groups):
                continue
        elif not passage_rxcuis & all_rxcuis:
            continue

        text = passage["source_text"]
        overlap = len(_tokens(text) & query_tokens)
        if query_tokens and not overlap:
            continue
        relevance = overlap / max(1, len(query_tokens))
        scored.append((relevance, int(passage.get("effective_time", 0)), passage))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    response["retrieval_metadata"]["lexical_candidates"] = len(scored)

    seen_fingerprints: dict[str, int] = {}
    verification_inputs: list[dict] = []
    for rank, (_score, _date, passage) in enumerate(scored, start=1):
        source_id = passage["source_record_id"]
        citation_url = _citation_url(source_id)
        fingerprint = _fingerprint(passage["source_text"])
        source_version = {
            "source_record_id": source_id,
            "citation_url": citation_url,
            "effective_time": passage.get("effective_time"),
            "version": passage.get("version"),
        }
        if fingerprint in seen_fingerprints:
            response["evidence"][seen_fingerprints[fingerprint]][
                "other_source_versions"
            ].append(source_version)
            continue

        metadata = passage.get("source_metadata", {})
        verification_inputs.append(
            {
                "source_record_id": source_id,
                "citation_url": citation_url,
                "extraction_status": passage.get("extraction_status"),
                "source_text": passage["source_text"],
            }
        )
        seen_fingerprints[fingerprint] = len(response["evidence"])
        response["evidence"].append(
            {
                "source": "openFDA drug label (demo fixture)",
                **source_version,
                "extraction_status": passage.get("extraction_status"),
                "matched_medications": [
                    {
                        "rxcui": rxcui,
                        "preferred_name": names_by_rxcui.get(rxcui),
                    }
                    for rxcui in passage.get("rxcuis", [])
                    if rxcui in all_rxcuis
                ],
                "matched_class_terms": metadata.get("matched_class_terms", []),
                "source_brand_names": metadata.get("brand_name", []),
                "source_generic_names": metadata.get("generic_name", []),
                "excerpt": _excerpt(passage["source_text"], query),
                "rank_score": round(1.0 / (60 + rank), 6),
                "lexical_rank": rank,
                "vector_rank": None,
                "other_source_versions": [],
                "demo_passage_id": passage["id"],
            }
        )
        if len(response["evidence"]) >= limit:
            break

    response["retrieval_status"] = (
        "evidence_found" if response["evidence"] else "no_evidence_found"
    )
    verification, passage_verifications = verify_evidence(resolved, verification_inputs)
    response["evidence_verification"] = verification
    for item, passage_verification in zip(
        response["evidence"], passage_verifications, strict=True
    ):
        item["verification"] = passage_verification
    return response


__all__ = [
    "demo_available",
    "load_demo_data",
    "resolve_demo_terms",
    "search_demo_evidence",
]
