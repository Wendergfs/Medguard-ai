"""Synthetic fixtures only. PostgreSQL tests require a disposable test DB."""

import os
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.database import evidence_engine
from app.ingestion.document import build, chunks, normalize
from app.ingestion.migrations import migrate
from app.ingestion.source import collect, fetch, read, records
from app.ingestion.store import persist, register

CFG = dict(size=7, overlap=2, limit=3, page_size=1, retries=0, names=["Synthetic"])
PAGE = dict(path="synthetic", sha256="test", retrieved="2025-01-01T00:00:00+00:00")


def synthetic(**kwargs):
    return build(
        dict(
            id="synthetic", set_id="synthetic-set", warnings=["Not  0.25 mg."], **kwargs
        ),
        PAGE,
        0,
        CFG,
    )


def client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr("app.ingestion.source.time.sleep", lambda s: None)
    monkeypatch.setenv("OPENFDA_API_KEY", "private-test-only")


@pytest.mark.parametrize("response", [b"invalid", b"{}", b'{"results":null}'])
def test_invalid_response(response):
    with client(lambda req: httpx.Response(200, content=response)) as http:
        with pytest.raises(RuntimeError):
            fetch(http, {}, dict(failures=[]), 0)


def test_rate_limit_and_empty():
    run = dict(failures=[], retries=0)
    responses = iter(
        [
            httpx.Response(429),
            httpx.Response(404, json={"error": {"code": "NOT_FOUND"}}),
        ]
    )
    with client(lambda req: next(responses)) as http:
        assert fetch(http, {}, run, 1)[1] == []
    assert run["retries"] == 1 and "429" in run["failures"][0]["reason"]


def test_retry_exhaustion():
    def timeout(req):
        raise httpx.ReadTimeout("secret")

    run = dict(failures=[], retries=0)
    with client(timeout) as http, pytest.raises(RuntimeError):
        fetch(http, {}, run, 2)
    assert len(run["failures"]) == 3 and run["retries"] == 2
    assert "secret" not in str(run)


def test_resume_and_checksum(tmp_path):
    calls = []

    def handler(req):
        skip = int(req.url.params["skip"])
        calls.append(skip)
        if calls == [0, 1]:
            raise KeyboardInterrupt
        return httpx.Response(
            200, json={"results": [{"id": str(skip)}] if skip < 2 else []}
        )

    run = dict(id="fixture", config=CFG, pages=[], failures=[], complete=False)
    with client(handler) as http:
        with pytest.raises(KeyboardInterrupt):
            collect(tmp_path, run, http)
        restored = read(tmp_path / "manifests/fixture.json")
        collect(tmp_path, restored, http)
    assert calls == [0, 1, 1, 2]
    assert "private-test-only" not in str(restored)
    assert [r["id"] for r, _, _ in records(tmp_path, restored)] == ["0", "1"]
    (tmp_path / restored["pages"][0]["path"]).write_bytes(b"{}")
    with pytest.raises(ValueError, match="Checksum"):
        list(records(tmp_path, restored))


def test_metadata_and_boundaries():
    d = synthetic(pregnancy=["Test", "Test", " "], openfda={"brand_name": ["Alpha"]})
    assert d["meta"]["brand_name"] == ["Alpha"] and d["meta"]["rxcui"] is None
    assert d["duplicates"] == 1
    assert [p["body"] for p in d["parts"]] == ["Not 0.25 mg.", "Test", "Test"]
    again = synthetic(
        pregnancy=["Test", "Test", " "], openfda={"brand_name": ["Alpha"]}
    )
    assert again == d
    changed = synthetic()
    assert d["doc"] == changed["doc"] and d["content"] != changed["content"]
    assert d["parts"][0]["pid"] != changed["parts"][0]["pid"]
    assert list(chunks("a b c. d e f g", 5, 1)) == [
        (0, 3, "a b c."),
        (2, 7, "c. d e f g"),
    ]


@pytest.mark.parametrize(
    "row", [{}, {"id": "x", "warnings": [" "]}, {"id": "x", "pregnancy": 44}]
)
def test_reject_invalid(row):
    with pytest.raises(ValueError):
        build(row, PAGE, 0, CFG)


def test_normalization_cache():
    service = Mock()
    service.normalize.side_effect = [
        dict(status="ambiguous", ingredients=[]),
        dict(status="resolved", ingredients=[dict(name="Test", rxcui="123")]),
    ]
    results = normalize(["Alpha", "alpha", "Beta"], service, {})
    assert results["Alpha"] == results["alpha"] and not results["alpha"]["ingredients"]
    assert results["Beta"]["ingredients"][0]["rxcui"] == "123"
    assert service.normalize.call_count == 2


@pytest.mark.parametrize("dated", [True, False])
def test_document_transaction(monkeypatch, dated):
    url = os.getenv("MEDGUARD_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = evidence_engine()
    migrate(engine)
    migrate(engine)
    rid = uuid4().hex
    register(engine, dict(id=rid, corpus_version="synthetic"))
    row = dict(id="synthetic-" + rid, set_id=rid, warnings=["Test only"])
    if dated:
        row.update(version="2", effective_time="20250101")
    original = build(row, PAGE, 0, CFG)
    with engine.begin() as c:
        assert persist(c, rid, original) == ("NEW", 0)
    other = uuid4().hex
    register(engine, dict(id=other, corpus_version="synthetic"))
    with engine.begin() as c:
        assert persist(c, other, original) == ("UNCHANGED", 0)
    row["warnings"] = ["Controlled synthetic correction"]
    correction = build(row, PAGE, 0, CFG)
    bad = dict(correction, parts=correction["parts"] * 2)
    with pytest.raises(IntegrityError), engine.begin() as c:
        persist(c, other, bad)
    with engine.begin() as c:
        assert c.scalar(
            text("SELECT active FROM corpus.versions WHERE vid=:vid"), original
        )
        assert persist(c, other, correction) == ("UPDATED", 1)
        assert persist(c, other, correction) == ("UPDATED", 1)
        assert c.execute(
            text("""SELECT body,corpus.passages.active FROM corpus.passages
            JOIN corpus.versions USING(vid) WHERE doc=:doc
            ORDER BY 2"""),
            original,
        ).all() == [("Test only", False), ("Controlled synthetic correction", True)]
        assert set(
            c.scalars(
                text("SELECT action FROM corpus.events WHERE rid=:r"), {"r": other}
            )
        ) == {"DEACTIVATE", "REINDEX"}
        if dated:
            row["version"] = "1"
            assert persist(c, other, build(row, PAGE, 0, CFG)) == ("SUPERSEDED", 0)
    engine.dispose()


def test_medguide_preserves_source_field():
    guide = build({"id": "test", "spl_medguide": ["Synthetic guide"]}, PAGE, 0, CFG)
    assert guide["parts"][0]["section"] == "spl_medguide"
    assert synthetic(spl_medguide=["Other"])["parts"][0]["section"] == "warnings"


def test_pipeline_recovery(tmp_path, monkeypatch):
    from app.ingestion import pipeline
    from app.ingestion.store import validate

    url = os.getenv("MEDGUARD_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = evidence_engine()
    migrate(engine)
    rid = uuid4().hex
    run = dict(
        id=rid,
        config={**CFG, "timeout": 1},
        pages=[],
        complete=False,
        failures=[],
        normalization={},
        corpus_version="synthetic",
    )
    first = dict(id=rid, warnings=["Synthetic only"])
    rows = [first, first, dict(id=rid + "-next", warnings=["Next synthetic"])]
    with client(
        lambda req: httpx.Response(
            200, json={"results": [rows[int(req.url.params["skip"])]]}
        )
    ) as http:
        collect(tmp_path, run, http)

    def interrupt(c, r, d):
        if d["label"] != rid:
            raise KeyboardInterrupt
        return persist(c, r, d)

    with monkeypatch.context() as patch:
        patch.setattr(pipeline, "persist", interrupt)
        with pytest.raises(KeyboardInterrupt):
            pipeline.process(tmp_path, run)
    pipeline.process(tmp_path, run)
    assert run["counts"]["NEW"] == 2
    assert run["counts"]["duplicate_records"] == 1
    assert validate(tmp_path, run) == {"versions": 2, "passages": 2}
    with engine.begin() as c:
        c.execute(
            text(
                "UPDATE corpus.passages SET first_word=1 WHERE vid IN "
                "(SELECT vid FROM corpus.versions WHERE rid=:r)"
            ),
            dict(r=rid),
        )
    with pytest.raises(ValueError, match="Passage mismatch"):
        validate(tmp_path, run)
    engine.dispose()
