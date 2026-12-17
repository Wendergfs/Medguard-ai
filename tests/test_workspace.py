"""Integration tests for the RAG, MCP, benchmarking and web workspace layer."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_entry_pages_are_served():
    home = client.get("/home")
    assert home.status_code == 200
    assert "Research workspace" in home.text
    assert "Ask MedGuard" in home.text
    user_app = client.get("/app")
    assert user_app.status_code == 200
    assert "What would you like to know?" in user_app.text
    assert client.get("/assets/user.js").status_code == 200
    browser_root = client.get("/", headers={"Accept": "text/html"})
    assert browser_root.status_code == 200
    assert "Research workspace" in browser_root.text


def test_workspace_is_served():
    response = client.get("/workspace")
    assert response.status_code == 200
    assert "MedGuard AI" in response.text
    assert client.get("/assets/styles.css").status_code == 200
    assert client.get("/assets/app.js").status_code == 200


def test_status_and_readiness():
    status = client.get("/api/status").json()
    assert status["framework"] == "LangGraph"
    assert status["tools"]["count"] >= 4
    assert len(status["features"]) == 5
    assert client.get("/ready").status_code == 200


def test_evidence_search_offline():
    response = client.post(
        "/evidence/search",
        json={"medications": ["warfarin"], "query": "INR monitoring"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["retrieval_status"] == "evidence_found"
    assert data["evidence"][0]["citation_url"].startswith("https://")


def test_rag_query_returns_cited_answer():
    response = client.post(
        "/rag/query",
        json={
            "medications": ["warfarin", "ibuprofen"],
            "query": "bleeding risk",
            "match_all_medications": True,
        },
    )
    assert response.status_code == 200
    data = response.json()
    generation = data["generation"]
    assert generation["abstained"] is False
    assert "[" in generation["answer"]
    assert generation["citations"]
    assert generation["clinical_conclusion"] is None
    assert data["tool_results"]["coverage_summary"]["evidence_count"] >= 1
    assert "use_tools" in data["workflow"]["steps"]


def test_rag_abstains_on_unknown_medication():
    response = client.post(
        "/rag/query",
        json={"medications": ["medguard-unrecognized-eval-term"], "query": None},
    )
    assert response.status_code == 200
    assert response.json()["generation"]["abstained"] is True


def test_analysis_workflow_includes_tools_and_generation():
    response = client.post(
        "/analysis/run",
        json={"medications": ["finerenone"], "query": "CYP3A4 inhibitor"},
    )
    assert response.status_code == 200
    data = response.json()
    assert "LangGraph" == data["workflow"]["framework"]
    assert data["workflow"]["tools_called"]
    assert "generation" in data


def test_mcp_tools_list_and_call():
    listed = client.post(
        "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    )
    assert listed.status_code == 200
    tools = listed.json()["result"]["tools"]
    assert any(tool["name"] == "rxnorm_resolve" for tool in tools)

    called = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "rxnorm_resolve",
                "arguments": {"medications": ["warfarin"]},
            },
        },
    )
    assert (
        called.json()["result"]["structuredContent"]["resolved_medications"][0][
            "status"
        ]
        == "resolved"
    )
    assert client.get("/mcp/tools").status_code == 200


def test_benchmark_endpoint():
    response = client.post("/api/benchmark", json={"suite": "all"})
    assert response.status_code == 200
    data = response.json()
    assert data["retrieval"]["cases"] == 5
    assert data["generation"]["cases"] == 5
    assert 0 <= data["retrieval"]["metrics"]["Hit@10"] <= 1
    assert 0 <= data["generation"]["metrics"]["groundedness"] <= 1
