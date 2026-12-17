import os
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import text

from app.core.database import evidence_engine
from app.ingestion.document import build
from app.ingestion.migrations import migrate
from app.ingestion.store import persist, register
from app.services.retrieval import Hit, search


def test_invalid_search():
    with pytest.raises(ValueError):
        search(None, "", top_k=0)


def test_active_search(monkeypatch):
    url = os.getenv("MEDGUARD_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Requires disposable PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = evidence_engine()
    migrate(engine)
    migrate(engine)
    rid = uuid4().hex
    register(engine, dict(id=rid, corpus_version="synthetic"))
    with engine.begin() as c:
        assert (
            c.scalar(text("SELECT count(*) FROM corpus.migrations WHERE revision=2"))
            == 1
        )

        def add(label, body, rx):
            doc = build(
                dict(id=label, warnings=[body]),
                dict(
                    path="fixture", sha256="test", retrieved="2026-01-01T00:00:00+00:00"
                ),
                0,
                dict(size=40, overlap=2),
            )
            doc["terms"] = {
                rid: dict(
                    status="resolved", ingredients=[dict(rxcui=rx, name="Synthetic")]
                )
            }
            persist(c, rid, doc)
            return doc["parts"][0]["pid"]

        add(rid, "Oldmarker", "101")
        pid = add(rid, "Newmarker", "101")
        assert not search(c, "Oldmarker").hits
        response = search(
            c, "Newmarker", medication=" " + rid.upper(), section="warnings"
        )
        assert response.resolution == "resolved"
        (hit,) = response.hits
        assert hit.pid == pid and hit.ingredient_rxcuis == ("101",)
        assert hit.body == "Newmarker" and hit.corpus_version == "synthetic"
        with pytest.raises(ValidationError):
            Hit.model_validate({**hit.model_dump(), "active": False})
        assert not search(c, "Newmarker", section="pregnancy").hits
        pid2 = add(rid + "other", "Newmarker", "102")
        result = search(c, "Newmarker", medication=rid)
        assert result.resolution == "ambiguous" and not result.hits
        assert search(c, "Newmarker", top_k=1).hits[0].pid == min(pid, pid2)
    engine.dispose()
