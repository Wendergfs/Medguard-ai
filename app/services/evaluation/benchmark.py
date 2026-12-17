"""Unified retrieval + generation benchmark.

Runs the tracked eval cases against the same source-agnostic search and
generation functions used by the API, so results are reproducible without a
running server. ``--suite retrieval|generation|all`` selects the suite.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from app.services.evaluation.metrics import (
    citation_metrics,
    hit_at_k,
    mean,
    ndcg_at_k,
    phrase_coverage,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)
from app.services.rag.generator import generate_grounded_answer
from app.services.retrieval.evidence_search import search_with_source

ROOT = Path(__file__).resolve().parents[3]
EVALS_DIR = ROOT / "evals"
K = 10


def _load(name: str) -> list[dict[str, Any]]:
    with (EVALS_DIR / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def benchmark_retrieval() -> dict[str, Any]:
    cases = _load("evidence_retrieval_cases.json")
    results = []
    for case in cases:
        request = case["request"]
        response = search_with_source(None, **request)
        retrieved = [
            str(item.get("source_record_id")) for item in response.get("evidence", [])
        ]
        expected = [str(value) for value in case.get("expected_source_record_ids", [])]
        verification = response.get("evidence_verification", {})
        expected_statuses = set(case.get("expected_verification_statuses", []))
        actual_statuses = {
            str(item.get("verification", {}).get("evidence_scope"))
            for item in response.get("evidence", [])
        }
        actual_statuses.add(str(verification.get("status")))
        results.append(
            {
                "name": case["name"],
                "retrieved": retrieved,
                "expected": expected,
                "hit_at_10": hit_at_k(retrieved, expected, K),
                "recall_at_10": recall_at_k(retrieved, expected, K),
                "precision_at_10": precision_at_k(retrieved, expected, K),
                "reciprocal_rank": reciprocal_rank(retrieved, expected),
                "ndcg_at_10": ndcg_at_k(retrieved, expected, K),
                "status_match": (
                    response.get("retrieval_status") == case.get("expected_status")
                ),
                "verification_match": (
                    not expected_statuses or bool(expected_statuses & actual_statuses)
                ),
            }
        )

    n = len(results)
    positive = [r for r in results if r["expected"]]
    negative = [r for r in results if not r["expected"]]
    return {
        "suite": "retrieval",
        "cases": n,
        "positive_cases": len(positive),
        "negative_controls": len(negative),
        "metrics": {
            "Hit@10": round(mean([r["hit_at_10"] for r in positive]), 4),
            "Recall@10": round(mean([r["recall_at_10"] for r in positive]), 4),
            "Precision@10": round(mean([r["precision_at_10"] for r in positive]), 4),
            "MRR": round(mean([r["reciprocal_rank"] for r in positive]), 4),
            "nDCG@10": round(mean([r["ndcg_at_10"] for r in positive]), 4),
            "status_accuracy": round(
                mean([float(r["status_match"]) for r in results]), 4
            ),
            "verification_accuracy": round(
                mean([float(r["verification_match"]) for r in results]), 4
            ),
            "negative_control_accuracy": round(
                mean([float(not r["retrieved"]) for r in negative]), 4
            ),
        },
        "case_results": results,
        "note": (
            "Synthetic smoke suite for pipeline regression, not clinical "
            "validation. Metrics use openFDA-style demo source IDs."
        ),
    }


def benchmark_generation() -> dict[str, Any]:
    cases = _load("generation_cases.json")
    results = []
    for case in cases:
        request = case["request"]
        response = search_with_source(None, **request)
        generation = generate_grounded_answer(
            request["medications"], request.get("query"), response
        )
        metrics = citation_metrics(
            generation["answer"],
            generation["citations"],
            case.get("expected_citation_source_ids", []),
        )
        should_abstain = bool(case.get("should_abstain"))
        results.append(
            {
                "name": case["name"],
                "mode": generation["mode"],
                "abstained": generation["abstained"],
                "abstention_correct": generation["abstained"] == should_abstain,
                "answer_relevance": round(
                    phrase_coverage(
                        generation["answer"], case.get("expected_phrases", [])
                    ),
                    4,
                ),
                **metrics,
            }
        )

    n = len(results)
    answered = [r for r in results if not r["abstained"]]
    return {
        "suite": "generation",
        "cases": n,
        "answered_cases": len(answered),
        "metrics": {
            "abstention_accuracy": round(
                mean([float(r["abstention_correct"]) for r in results]), 4
            ),
            "citation_precision": round(
                mean([r["citation_precision"] for r in answered]), 4
            ),
            "citation_recall": round(mean([r["citation_recall"] for r in answered]), 4),
            "groundedness": round(mean([r["groundedness"] for r in answered]), 4),
            "answer_relevance": round(
                mean([r["answer_relevance"] for r in results]), 4
            ),
        },
        "case_results": results,
        "note": (
            "Groundedness is a deterministic lexical support proxy: the share "
            "of answer terms present in cited passages. No LLM judge is used."
        ),
    }


def run_benchmark(suite: str = "all") -> dict[str, Any]:
    normalized = suite.strip().casefold()
    if normalized not in {"all", "retrieval", "generation"}:
        raise ValueError("suite must be one of: all, retrieval, generation")

    report: dict[str, Any] = {"suite": normalized, "data_source": "demo_fixture"}
    if normalized in {"all", "retrieval"}:
        report["retrieval"] = benchmark_retrieval()
    if normalized in {"all", "generation"}:
        report["generation"] = benchmark_generation()

    suites = [
        value for key, value in report.items() if key in {"retrieval", "generation"}
    ]
    report["summary"] = {
        "suites_run": len(suites),
        "total_cases": sum(int(item["cases"]) for item in suites),
        "status": "completed",
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run MedGuard AI benchmarks")
    parser.add_argument(
        "--suite", default="all", choices=["all", "retrieval", "generation"]
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    report = run_benchmark(args.suite)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
