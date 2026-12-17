import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services.intelligence import csv_cell
from app.services.store import Conflict, QueueFull, Store
from app.services.worker import process_one

HEADERS = {"X-API-Key": "x" * 32}


@pytest.fixture
def config(tmp_path):
    return Settings(
        _env_file=None,
        medguard_mode="demo",
        medguard_api_key="x" * 32,
        medguard_db_path=tmp_path / "research.db",
        medguard_worker_enabled=False,
        neo4j_uri="",
    )


@pytest.fixture
def client(config):
    return TestClient(create_app(config))


def start(client):
    response = client.post(
        "/api/v2/sessions",
        headers=HEADERS,
        json={"names": ["Research Alpha", "Research Beta"], "research_only": True},
    )
    assert response.status_code == 202
    return response.json()["id"]


def test_auth(client):
    assert client.get("/api/v2/sessions").status_code == 401
    assert client.get("/api/v2/sessions", headers=HEADERS).status_code == 200
    assert client.get("/ready").json()["status"] == "ready"


def test_invalid_payload(client):
    assert (
        client.post(
            "/api/v2/sessions",
            headers=HEADERS,
            json={"names": ["123"], "research_only": True},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v2/sessions",
            headers=HEADERS,
            json={"names": ["Research Alpha"], "research_only": False},
        ).status_code
        == 422
    )


def test_complete_workflow_export_review_delete(client, config):
    jid = start(client)
    assert process_one(client.app.state.store, config)
    path = "/api/v2/sessions/" + jid
    session = client.get(path, headers=HEADERS).json()
    assert session["status"] == "completed"
    assert session["progress"] == 100
    key = session["report"]["references"][0]["key"]
    assert (
        client.put(
            path + "/review",
            headers=HEADERS,
            json={"reference_key": key, "decision": "include"},
        ).status_code
        == 200
    )
    assert (
        client.get(path, headers=HEADERS).json()["reviews"][key]["decision"]
        == "include"
    )
    search = client.post(path + "/search", headers=HEADERS, json={"query": "synthetic"})
    assert search.json()["results"]
    assert client.get(path + "/graph", headers=HEADERS).json()["nodes"]
    assert client.get(path + "/export/json", headers=HEADERS).json()["id"] == jid
    assert "metadata_sha256" in client.get(path + "/export/csv", headers=HEADERS).text
    assert Store(config.medguard_db_path).get(jid)["status"] == "completed"
    assert client.delete(path, headers=HEADERS).status_code == 204
    assert client.get(path, headers=HEADERS).status_code == 404


def test_cancel_queued(client):
    jid = start(client)
    path = "/api/v2/sessions/" + jid
    assert client.post(path + "/cancel", headers=HEADERS).status_code == 200
    assert client.get(path, headers=HEADERS).json()["status"] == "cancelled"
    assert client.get(path + "/export/json", headers=HEADERS).status_code == 409


def test_queue_bounds_and_lease(tmp_path):
    store = Store(tmp_path / "queue.db", limit=1)
    jid = store.enqueue(["Research Alpha"], "demo")
    with pytest.raises(QueueFull):
        store.enqueue(["Research Beta"], "demo")
    job = store.claim("demo")
    assert job["id"] == jid
    assert store.claim("demo") is None
    with pytest.raises(Conflict):
        store.delete(jid)
    store.finish(jid, "wrong-lease", {})
    assert store.get(jid)["status"] == "running"
    store.finish(jid, job["lease"])
    assert store.get(jid)["status"] == "failed"


def test_recovered_queue(config):
    store = Store(config.medguard_db_path)
    identifier = store.enqueue(["Research Alpha"], "demo")
    assert Store(config.medguard_db_path).claim("live") is None
    assert Store(config.medguard_db_path).claim("demo")["id"] == identifier


def test_stale_running_job(config):
    store = Store(config.medguard_db_path)
    jid = store.enqueue(["Research Alpha"], "demo")
    store.claim("demo")
    with store.connect() as conn:
        conn.execute(
            "UPDATE jobs SET updated_at='2000-01-01T00:00:00+00:00' WHERE id=?", (jid,)
        )
    assert store.claim("demo") is None
    assert store.get(jid)["error_code"] == "lease_expired"


def test_async_worker(config):
    config.medguard_worker_enabled = True
    with TestClient(create_app(config)) as browser:
        jid = start(browser)
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            response = browser.get("/api/v2/sessions/" + jid, headers=HEADERS).json()
            if response["status"] == "completed":
                break
            time.sleep(0.1)
        assert response["status"] == "completed"


def test_no_key_fails_closed(tmp_path):
    config = Settings(
        _env_file=None, medguard_api_key="", medguard_db_path=tmp_path / "a.db"
    )
    client = TestClient(create_app(config))
    assert client.get("/ready").status_code == 503
    assert client.get("/api/v2/sessions").status_code == 503


def test_dashboard_and_security_headers(client):
    response = client.get("/workspace")
    assert response.status_code == 200
    assert "Research overview" in response.text
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
    assert client.get("/assets/styles.css").status_code == 200
    assert (
        client.get("/api/v2/sessions/" + str(uuid4()), headers=HEADERS).status_code
        == 404
    )


def test_csv_safety():
    assert csv_cell(" =1+1") == "' =1+1"
    assert csv_cell("normal") == "normal"


def test_configured_graph_readiness_fails_when_unavailable(config, monkeypatch):
    from app.services.graph import GraphStore

    config.medguard_mode = "live"
    config.neo4j_uri = "bolt://localhost:7687"
    monkeypatch.setattr(GraphStore, "ready", lambda self: "unavailable")
    client = TestClient(create_app(config))
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["neo4j"] == "unavailable"


def test_configured_graph_readiness_connected(config, monkeypatch):
    from app.services.graph import GraphStore

    config.medguard_mode = "live"
    config.neo4j_uri = "bolt://localhost:7687"
    monkeypatch.setattr(GraphStore, "ready", lambda self: "connected")
    client = TestClient(create_app(config))
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["neo4j"] == "connected"


def test_rxnorm_route(client, monkeypatch):
    from app.api import rxnorm

    async def unavailable(**kwargs):
        raise rxnorm.RxNormServiceError("internal detail")

    monkeypatch.setattr(rxnorm, "search_rxnorm_medications", unavailable)
    url = "/api/v1/rxnorm/search"
    assert client.get(url, params={"term": "Alpha"}).status_code == 401
    assert client.get(url, params={"term": "  "}, headers=HEADERS).status_code == 422
    response = client.get(url, params={"term": "Alpha"}, headers=HEADERS)
    assert response.status_code == 502 and "internal detail" not in response.text


def test_evidence_auth(client):
    for route in ("answer", "search"):
        path = "/api/v2/evidence/" + route
        assert client.post(path, json={"query": "example"}).status_code == 401
        assert (
            client.post(path, json={"query": " "}, headers=HEADERS).status_code == 422
        )
    assert client.get("/api/v2/evidence/index").status_code == 401
