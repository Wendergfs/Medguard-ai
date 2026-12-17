from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


PROJECT_ROOT = Path(__file__).resolve().parents[3]
CASES_FILE = PROJECT_ROOT / "evals" / "agent_workflow_cases.json"
API_BASE_URL = os.getenv("MEDGUARD_API_URL", "http://127.0.0.1:8000")
WORKFLOW_URL = f"{API_BASE_URL.rstrip('/')}/analysis/run"


def post_analysis(request_body: dict) -> dict:
    request = Request(
        WORKFLOW_URL,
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
            f"Analysis API returned HTTP {error.code}: {detail}"
        ) from error
    except URLError as error:
        raise RuntimeError(
            f"Could not connect to {WORKFLOW_URL}: {error.reason}"
        ) from error


def run_evaluation() -> int:
    with CASES_FILE.open("r", encoding="utf-8") as cases_file:
        cases = json.load(cases_file)

    passed_cases = 0
    for case in cases:
        try:
            payload = post_analysis(case["request"])
        except RuntimeError as error:
            print(f"FAIL {case['name']}: {error}")
            continue

        workflow = payload.get("workflow", {})
        checks = {
            "analysis_status": payload.get("analysis_status")
            == case["expected_analysis_status"],
            "retrieval_attempts": workflow.get("retrieval_attempts")
            == case["expected_retrieval_attempts"],
            "query_broadened": workflow.get("query_broadened")
            == case["expected_query_broadened"],
        }
        passed = all(checks.values())
        passed_cases += int(passed)
        print(
            f"{'PASS' if passed else 'FAIL'} {case['name']}: "
            f"analysis_status={payload.get('analysis_status')}, "
            f"retrieval_attempts={workflow.get('retrieval_attempts')}, "
            f"query_broadened={workflow.get('query_broadened')}"
        )

    print(f"\nWorkflow cases passed: {passed_cases}/{len(cases)}")
    return 0 if passed_cases == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(run_evaluation())
