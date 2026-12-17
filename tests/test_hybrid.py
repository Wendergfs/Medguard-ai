import os
from uuid import uuid4

import numpy as np
import pytest
from sqlalchemy import text

from app.core.database import evidence_engine
from app.ingestion.document import build
from app.ingestion.migrations import migrate
from app.ingestion.store import persist, register
from app.services.bge import ROOT, encode, windows
from app.services.dense import dense, manifest
from app.services.grounded import Selection, answer
from app.services.hybrid import Request, fuse, retrieve
from app.services.retrieval import Hit, SearchResult
from app.services.sync import retry, sync
from app.services.vectors import client, ensure, points


def hit(pid):
    return Hit(
        pid=pid,
        doc="d",
        vid="v",
        body="Synthetic trial included twelve adult participants.",
        url="fixture",
        section="warnings",
        ingredient_rxcuis=(),
        label_rxcuis=(),
        checksum="sha",
        active=True,
        method="postgres_fts",
        score=0.5,
        corpus_version="test",
    )


def test_rrf():
    a, b, c = map(hit, "abc")
    result = fuse([a, a, b], [b, c])
    assert [h.pid for h in result] == ["b", "a", "c"]
    assert result[0].score == pytest.approx(1 / 61 + 1 / 62)
    assert result[0].dense_rank == 1 and result[0].lexical_rank == 2
    assert [h.pid for h in fuse([b], [a])] == ["a", "b"]
    assert fuse([], []) == []
    assert fuse([], [a])[0].score == fuse([a], [])[0].score == 1 / 61


@pytest.mark.parametrize(
    "ref,quote,ok",
    [
        (1, hit("a").body, True),
        (2, hit("a").body, False),
        (1, "Unsupported.", False),
        (0, "", False),
    ],
)
def test_claim(ref, quote, ok):
    result = SearchResult(resolution="unfiltered", hits=[hit("a")])
    out = answer(
        "Synthetic trial?", result, lambda *_: Selection(reference=ref, quote=quote)
    )
    assert bool(out["citations"]) == ok and out["abstained"] != ok
    if ok:
        assert out["citations"][0]["pid"] == "a"
    assert answer("moon rover", result)["abstained"]
    assert answer("Can I take synthetic trial?", result)["abstained"]


def test_retry(monkeypatch):
    monkeypatch.setattr("app.services.sync.time.sleep", lambda _: None)
    attempts = iter([False, False, True])

    def transient():
        if not next(attempts):
            raise TimeoutError
        return True

    assert retry(transient)
    with pytest.raises(StopIteration):
        retry(transient)


def test_wrong_collection():
    class Fake:
        def collection_exists(self, name):
            return True

        def get_collection(self, name):
            return self

        payload_schema = {"section": 1, "ingredient_rxcuis": 1}

        @property
        def config(self):
            return self

        params = vectors = config
        size = 32

    with pytest.raises(ValueError):
        ensure(Fake())


@pytest.mark.skipif(
    not (ROOT / "model_optimized.onnx").exists(), reason="Requires local BGE"
)
def test_real_bge():
    body = "research " * 1100
    parts = list(windows(body))
    assert (
        parts[0][:3] == (0, 510, 1100) and parts[1][0] == 462 and parts[-1][1] == 1100
    )
    v = encode([parts[0][-1]])[0]
    assert len(v) == 384 and np.linalg.norm(v) == pytest.approx(1)
    with pytest.raises(ValueError):
        encode([body])
    assert list(points(hit("x"), 1)) == list(points(hit("x"), 1))


def test_events(monkeypatch):
    url = os.getenv("MEDGUARD_TEST_DATABASE_URL")
    if not url or os.getenv("MG_TEST_VECTOR") != "1":
        pytest.skip("Requires isolated services")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = evidence_engine()
    migrate(engine)
    rid = uuid4().hex
    register(engine, dict(id=rid, corpus_version="synthetic"))
    q = client()
    name = "test_" + rid
    assert not q.collection_exists(name)
    try:
        with engine.connect() as c:

            def add(body, rx="101", label=rid):
                doc = build(
                    dict(id=label, warnings=[body]),
                    dict(
                        path="fixture",
                        sha256="test",
                        retrieved="2026-01-01T00:00:00+00:00",
                    ),
                    0,
                    dict(size=40, overlap=2),
                )
                doc["terms"] = {
                    rid: dict(
                        status="resolved",
                        ingredients=[dict(rxcui=rx, name="Synthetic")],
                    )
                }
                persist(c, rid, doc)
                return doc["parts"][0]["pid"]

            old = add("Synthetic warning first.")
            snap = manifest(c)[0]
            assert sync(c, q, name)["pending"] >= 1
            assert sync(c, q, name)["pending"] == 0
            stmt = text("""INSERT INTO corpus.events(rid,pid,action)
   VALUES (:rid,:pid,'INDEX')""")
            c.execute(stmt, dict(rid=rid, pid=old))
            assert sync(c, q, name)["pending"] == 1

            def lookup(section="warnings"):
                return dense(c, "Synthetic warning", "101", section, 10, q, name)

            assert old in [h.pid for h in lookup()]
            new = add("Synthetic warning revised.")
            assert manifest(c)[0] != snap
            assert old not in [h.pid for h in lookup()]
            with monkeypatch.context() as patch:
                patch.setattr(
                    "app.services.sync.encode",
                    lambda _: (_ for _ in ()).throw(TimeoutError()),
                )
                with pytest.raises(TimeoutError):
                    sync(c, q, name)
            status = sync(c, q, name)
            assert status["stale"] == 1 and status["pending"] == 1
            assert any(h.pid == new and h.body.endswith("revised.") for h in lookup())
            assert new not in [h.pid for h in lookup("pregnancy")]
            assert sync(c, q, name, check=True)["pending"] == 0
            with c.begin_nested() as transaction:
                c.execute(text("DELETE FROM corpus.events WHERE pid=:p"), {"p": new})
                c.execute(
                    text("UPDATE corpus.passages SET active=false WHERE pid=:p"),
                    {"p": new},
                )
                with pytest.raises(ValueError, match="Orphans"):
                    sync(c, q, name)
                transaction.rollback()

            def offline(*_):
                raise TimeoutError

            monkeypatch.setattr("app.services.hybrid.dense", offline)
            req = Request(query="revised", medication=rid)
            result = retrieve(c, req)
            assert result.mode == "postgres_fts" and result.degraded and result.hits
            add("Synthetic trial.", "102", rid + "b")
            assert retrieve(c, req).resolution == "ambiguous"
            assert not retrieve(c, req).hits
    finally:
        if q.collection_exists(name):
            q.delete_collection(name)
        q.close()
        engine.dispose()
