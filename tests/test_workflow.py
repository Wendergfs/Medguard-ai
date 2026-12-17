from pathlib import Path

import httpx

from app.core.config import Settings
from app.services.intelligence import graph_projection, rank
from app.services.workflow import run_research
from app.tools.evidence import DemoSources, LiveSources, verify
from app.tools.http import PublicHTTP, SourceError


def settings(tmp_path, mode="demo"):
    return Settings(
        _env_file=None,
        medguard_mode=mode,
        medguard_db_path=tmp_path / "test.sqlite3",
        medguard_api_key="a" * 32,
        medguard_worker_enabled=False,
        neo4j_uri="",
    )


def test_demo_uses_actual_langgraph_and_synthetic_sources(tmp_path):
    result = run_research(["Research Alpha", "Research Beta"], settings(tmp_path))
    assert result["mode"] == "demo"
    assert len(result["references"]) == 4
    assert len(result["workflow"]["topics"]) == 3
    assert len(result["workflow"]["steps"]) == 5
    assert result["workflow"]["clinical_conclusion"] is None
    assert result["workflow"]["coverage"] == "workflow_completed"
    assert all(r["synthetic"] and r["url"] is None for r in result["references"])
    assert len(result["snapshot_sha256"]) == 64


def test_search_and_graph(tmp_path):
    result = run_research(["Research Alpha", "Research Beta"], settings(tmp_path))
    ranked = rank(result, "synthetic bibliographic study")
    assert ranked and ranked[0]["metadata_relevance"] > 0
    assert rank(result, "notpresentword") == []
    graph = graph_projection(result)
    assert len(graph["nodes"]) == 9
    assert {edge["relationship"] for edge in graph["edges"]} == {
        "COVERS",
        "RETURNED_REFERENCE",
    }


def test_unresolved_input(tmp_path):
    report = run_research(["Unknown"], settings(tmp_path))
    assert report["workflow"]["coverage"] == "partial"
    assert not report["references"]


class FailingSources(DemoSources):
    def literature(self, first, second):
        raise SourceError("fixture", "unavailable")


def test_partial_evidence_is_not_failure(tmp_path):
    report = run_research(
        ["Research Alpha", "Research Beta"],
        settings(tmp_path),
        sources=FailingSources(),
    )
    assert report["workflow"]["coverage"] == "partial"
    assert len(report["references"]) == 2
    assert report["workflow"]["errors"]


def test_rejects_spoofed_reference():
    records = [
        {
            "key": "pubmed:123",
            "identifier": "123",
            "source": "PubMed",
            "url": "https://example.com",
            "title": "Synthetic test",
        }
    ]
    assert verify(records, "live") == ([], 1)


def test_live_adapters_with_mocked_json():
    def handler(request):
        path = request.url.path
        if path.endswith("/rxcui.json"):
            name = request.url.params["name"]
            return httpx.Response(
                200,
                json={"idGroup": {"rxnormId": ["101" if name == "Alpha" else "102"]}},
            )
        if path.endswith("properties.json"):
            return httpx.Response(
                200,
                json={
                    "properties": {
                        "tty": "IN",
                        "name": "Alpha" if "/101/" in path else "Beta",
                    }
                },
            )
        if path.endswith("label.json"):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "set_id": "11111111-2222-4333-8444-555555555555",
                            "openfda": {"generic_name": ["ALPHA", "BETA"]},
                            "effective_time": "20250101",
                            "drug_interactions": ["Synthetic placeholder"],
                        }
                    ]
                },
            )
        if path.endswith("esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": ["99999"]}})
        if path.endswith("esummary.fcgi"):
            return httpx.Response(
                200,
                json={
                    "result": {
                        "99999": {
                            "title": "Synthetic article metadata",
                            "pubdate": "2025",
                            "fulljournalname": "Synthetic journal",
                            "pubtype": ["Review"],
                        }
                    }
                },
            )
        return httpx.Response(404)

    http = PublicHTTP(transport=httpx.MockTransport(handler))
    try:
        sources = LiveSources(http)
        a = sources.normalize("Alpha")["ingredients"][0]
        b = sources.normalize("Beta")["ingredients"][0]
        assert a["rxcui"] == "101" and b["rxcui"] == "102"
        assert len(verify(sources.labels(a), "live")[0]) == 1
        assert len(verify(sources.literature(a, b), "live")[0]) == 1
    finally:
        http.close()


def test_brand_related_ingredient():
    def handler(request):
        if request.url.path.endswith("rxcui.json"):
            return httpx.Response(200, json={"idGroup": {"rxnormId": ["550"]}})
        if request.url.path.endswith("properties.json"):
            return httpx.Response(
                200, json={"properties": {"tty": "BN", "name": "Brand"}}
            )
        return httpx.Response(
            200,
            json={
                "relatedGroup": {
                    "conceptGroup": [
                        {
                            "conceptProperties": [
                                {
                                    "rxcui": "100",
                                    "name": "Synthetic Ingredient",
                                    "tty": "IN",
                                }
                            ]
                        }
                    ]
                }
            },
        )

    http = PublicHTTP(transport=httpx.MockTransport(handler))
    try:
        result = LiveSources(http).normalize("Synthetic Brand")
        assert result["method"] == "single_related_ingredient"
        assert result["ingredients"][0]["rxcui"] == "100"
    finally:
        http.close()


def test_rate_limit_is_explicit():
    http = PublicHTTP(transport=httpx.MockTransport(lambda _: httpx.Response(429)))
    try:
        try:
            http.get("fixture", "https://example.com")
        except SourceError as exc:
            assert exc.reason == "rate_limited"
        else:
            raise AssertionError("Expected rate-limit failure")
    finally:
        http.close()


def test_local_metadata_index(tmp_path: Path):
    index = tmp_path / "label.jsonl"
    index.write_text(
        '{"rxcui":["101"],"set_id":"11111111-2222-4333-8444-555555555555",'
        '"generic_names":["Synthetic"],"interaction_present":true}\n'
    )
    http = PublicHTTP()
    try:
        refs = LiveSources(http, label_index=index).local_labels(
            {"rxcui": "101", "name": "Synthetic"}
        )
        assert refs[0]["origin"] == "local_audit_index"
        assert len(verify(refs, "live")[0]) == 1
    finally:
        http.close()


def test_graph_retrieval_adapter_in_workflow(tmp_path):
    class MockGraph:
        enabled = True

        def index_and_retrieve(self, topic, ingredients, refs):
            return refs

    result = run_research(
        ["Research Alpha", "Research Beta"], settings(tmp_path), graph=MockGraph()
    )
    assert all(t["graph_status"] == "available" for t in result["workflow"]["topics"])
    assert any(
        e["relationship"] == "INDEXED_REFERENCE"
        for e in graph_projection(result)["edges"]
    )


def test_openfda_rejects_unrelated_metadata():
    queries = []

    def handler(request):
        queries.append(request.url.params["search"])
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "set_id": "11111111-2222-4333-8444-555555555555",
                        "openfda": {"generic_name": ["Other"]},
                        "drug_interactions": ["Synthetic raw text"],
                    }
                ]
            },
        )

    http = PublicHTTP(transport=httpx.MockTransport(handler))
    try:
        ingredient = {"rxcui": "101", "name": "Alpha"}
        assert LiveSources(http).labels(ingredient) == []
        assert queries == ['openfda.generic_name.exact:"ALPHA"', 'openfda.rxcui:"101"']
        assert all(
            item.get("drug_interactions") is True
            for _, response in http.cache.values()
            for item in response["results"]
        )
    finally:
        http.close()


def test_explicit_openfda_no_matches():
    http = PublicHTTP(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
        )
    )
    try:
        assert LiveSources(http).labels({"rxcui": "101", "name": "Alpha"}) == []
    finally:
        http.close()
