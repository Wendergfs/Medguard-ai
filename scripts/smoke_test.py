"""Exercise a running HTTP API in explicitly synthetic demo mode."""

import argparse
import time
from uuid import UUID

import httpx
from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    medguard_api_key: str


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--session-id", type=UUID, help="Verify an existing persisted session"
    )
    args = parser.parse_args()
    config = Config()
    headers = {"X-API-Key": config.medguard_api_key}
    with httpx.Client(
        base_url="http://127.0.0.1:8000",
        timeout=12,
        headers=headers,
        trust_env=False,
    ) as client:
        for endpoint in ("/health", "/ready", "/workspace"):
            client.get(endpoint).raise_for_status()
        assert (
            client.get("/api/v2/status", headers={"X-API-Key": "invalid"}).status_code
            == 401
        )
        status = client.get("/api/v2/status")
        status.raise_for_status()
        if status.json()["mode"] != "demo":
            raise SystemExit("Smoke test requires MEDGUARD_MODE=demo.")
        if args.session_id:
            identifier = str(args.session_id)
        else:
            job = client.post(
                "/api/v2/sessions",
                json={
                    "names": ["Research Alpha", "Research Beta"],
                    "research_only": True,
                },
            )
            job.raise_for_status()
            identifier = job.json()["id"]
        path = "/api/v2/sessions/" + identifier
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            response = client.get(path)
            response.raise_for_status()
            state = response.json()
            if state["status"] in {"completed", "failed"}:
                break
            time.sleep(0.5)

        assert state["status"] == "completed"
        assert len(state["report"]["references"]) == 4
        key = state["report"]["references"][0]["key"]
        if args.session_id:
            assert state["reviews"][key]["decision"] == "include"
        else:
            review = client.put(
                path + "/review",
                json={"reference_key": key, "decision": "include"},
            )
            review.raise_for_status()
        for endpoint in ("/graph", "/export/json", "/export/csv"):
            client.get(path + endpoint).raise_for_status()
        results = client.post(path + "/search", json={"query": "synthetic"})
        results.raise_for_status()
        assert results.json()["results"]
        print(
            "PASS: HTTP API, queue, LangGraph demo, search, review, exports and graph."
        )
        print("SESSION_ID=" + identifier)


if __name__ == "__main__":
    main()
