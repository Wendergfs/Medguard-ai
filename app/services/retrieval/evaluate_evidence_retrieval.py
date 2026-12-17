from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CASES_FILE = PROJECT_ROOT / "evals" / "evidence_retrieval_cases.json"
API_BASE_URL = os.getenv("MEDGUARD_API_URL", "http://127.0.0.1:8000")
SEARCH_URL = f"{API_BASE_URL.rstrip('/')}/evidence/search"


def collect_source_ids(evidence: list[dict]) -> set[str]:
    source_ids = set()
    for item in evidence:
        source_id = item.get("source_record_id")
        if source_id:
            source_ids.add(source_id)
        for version in item.get("other_source_versions", []):
            source_id = version.get("source_record_id")
            if source_id:
                source_ids.add(source_id)
    return source_ids


def collect_resolved_rxcuis(response: dict) -> set[str]:
    return {
        candidate["rxcui"]
        for medication in response.get("resolved_medications", [])
        for candidate in medication.get("candidates", [])
    }


def post_search(request_body: dict) -> dict:
    request = Request(
        SEARCH_URL,
        data=json.dumps(request_body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(
            f"Evidence API returned HTTP {error.code}: {detail}"
        ) from error
    except URLError as error:
        raise RuntimeError(
            f"Could not connect to {SEARCH_URL}: {error.reason}"
        ) from error


def run_evaluation(require_vector: bool = False) -> int:
    with CASES_FILE.open("r", encoding="utf-8") as cases_file:
        cases = json.load(cases_file)

    passed_cases = 0
    retrieval_hits = 0
    positive_cases = sum(bool(case["expected_source_record_ids"]) for case in cases)

    for case in cases:
        try:
            payload = post_search(case["request"])
        except RuntimeError as error:
            print(f"FAIL {case['name']}: {error}")
            continue

        expected_ids = set(case["expected_source_record_ids"])
        actual_ids = collect_source_ids(payload.get("evidence", []))
        expected_rxcuis = set(case["expected_rxcuis"])
        actual_rxcuis = collect_resolved_rxcuis(payload)

        status_ok = payload.get("retrieval_status") == case["expected_status"]
        verifier_status = payload.get("evidence_verification", {}).get("status")
        expected_verification_statuses = set(
            case.get("expected_verification_statuses", [])
        )
        verification_ok = (
            not expected_verification_statuses
            or verifier_status in expected_verification_statuses
        )
        resolution_ok = expected_rxcuis.issubset(actual_rxcuis)
        retrieval_metadata = payload.get("retrieval_metadata", {})
        vector_expected = bool(expected_rxcuis and case["request"].get("query"))
        vector_ok = (
            not require_vector
            or not vector_expected
            or (
                retrieval_metadata.get("vector_status") == "ready"
                and retrieval_metadata.get("mode") == "hybrid_rrf"
                and retrieval_metadata.get("vector_candidates", 0) > 0
            )
        )
        hit = bool(expected_ids & actual_ids) if expected_ids else True
        if expected_ids:
            retrieval_hits += int(hit)

        passed = status_ok and verification_ok and resolution_ok and vector_ok and hit
        passed_cases += int(passed)
        print(
            f"{'PASS' if passed else 'FAIL'} {case['name']}: "
            f"status={payload.get('retrieval_status')}, "
            f"expected_source_hit={hit}, "
            f"expected_rxcuis_resolved={resolution_ok}, "
            f"verification={verifier_status}, "
            f"verification_expected={verification_ok}, "
            f"retrieval_mode={retrieval_metadata.get('mode')}, "
            f"vector_status={retrieval_metadata.get('vector_status')}"
        )

    hit_at_k = retrieval_hits / positive_cases if positive_cases else 0.0
    print(f"\nEvidence Hit@10: {retrieval_hits}/{positive_cases} ({hit_at_k:.0%})")
    print(f"Cases passed: {passed_cases}/{len(cases)}")
    return 0 if passed_cases == len(cases) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Evaluate lexical and hybrid evidence retrieval."
    )
    parser.add_argument(
        "--require-vector",
        action="store_true",
        help="Fail query cases unless Qdrant semantic retrieval is available.",
    )
    raise SystemExit(run_evaluation(require_vector=parser.parse_args().require_vector))
