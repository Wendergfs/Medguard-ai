"""Canonical lexical search adapted from Rayen 399bca9, without legacy IDs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

Mode = Literal["postgres_fts", "qdrant_dense", "hybrid_rrf"]


class Hit(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=False)
    pid: str = Field(min_length=1)
    doc: str = Field(min_length=1)
    vid: str = Field(min_length=1)
    body: str = Field(min_length=1)
    url: str = Field(min_length=1)
    section: str
    ingredient_rxcuis: tuple[str, ...]
    label_rxcuis: tuple[str, ...]
    checksum: str
    active: Literal[True]
    method: Mode
    lexical_rank: int | None = None
    dense_rank: int | None = None
    lexical_score: float | None = None
    similarity: float | None = None
    score: float = Field(ge=-1, allow_inf_nan=False)
    corpus_version: str


class SearchResult(BaseModel):
    source: Literal["corpus.postgresql"] = "corpus.postgresql"
    resolution: Literal[
        "unfiltered", "resolved", "ambiguous", "unresolved", "needs_ingredient_review"
    ]
    hits: list[Hit]
    mode: Mode = "postgres_fts"
    degraded: str | None = None
    snapshot: str | None = None
    embedding: str | None = None
    collection: str | None = None


# Rayen 399bca9 evidence_retriever: English FTS, exact normalized lookup.
LOOKUP = """
SELECT DISTINCT m.status,m.rxcui FROM corpus.mentions m
JOIN corpus.versions v USING(vid)
WHERE v.active AND lower(btrim(m.term))=lower(btrim(:term))
"""
COLUMNS = """
SELECT p.pid,v.doc,v.vid,p.body,v.url,p.section,p.checksum,p.active,
       ARRAY(SELECT DISTINCT m.rxcui FROM corpus.mentions m
             WHERE m.vid=v.vid AND m.status='resolved' AND m.rxcui IS NOT NULL
             ORDER BY m.rxcui) AS ingredient_rxcuis,
       COALESCE(v.meta->'rxcui','[]'::jsonb) AS label_rxcuis,
       r.corpus_version,'postgres_fts' AS method,
"""
SEARCH = f"""
WITH q AS (SELECT websearch_to_tsquery('english',:query) AS value)
{COLUMNS}       ts_rank_cd(to_tsvector('english',p.body),q.value) AS score
FROM corpus.passages p JOIN corpus.versions v USING(vid)
JOIN corpus.runs r USING(rid) CROSS JOIN q
WHERE p.active AND v.active AND to_tsvector('english',p.body) @@ q.value
AND (CAST(:section AS text) IS NULL OR p.section=:section)
AND (CAST(:rx AS text) IS NULL OR EXISTS(
    SELECT 1 FROM corpus.mentions m WHERE m.vid=v.vid
    AND m.status='resolved' AND m.rxcui=:rx))
ORDER BY score DESC,p.pid LIMIT :k
"""


def search(
    conn,
    query: str,
    *,
    medication: str | None = None,
    section: str | None = None,
    top_k: int = 10,
) -> SearchResult:
    """Read only. Never relax a failed medication filter."""
    if not query.strip() or not 1 <= top_k <= 100:
        raise ValueError("Expected query and top_k in 1..100")
    rx, failure = resolve(conn, medication)
    if failure:
        return failure
    rows = conn.execute(
        text(SEARCH), dict(query=query, section=section, rx=rx, k=top_k)
    )
    hits = [
        Hit.model_validate(dict(row, label_rxcuis=row["label_rxcuis"] or []))
        for row in rows.mappings()
    ]
    return SearchResult(resolution="resolved" if rx else "unfiltered", hits=hits)


def resolve(conn, medication):
    rx = None
    if medication is not None:
        rows = conn.execute(text(LOOKUP), {"term": medication}).all()
        ids = {r.rxcui for r in rows if r.rxcui}
        statuses = {r.status for r in rows}
        if len(ids) > 1 or "ambiguous" in statuses:
            return None, SearchResult(resolution="ambiguous", hits=[])
        if "needs_ingredient_review" in statuses:
            return None, SearchResult(resolution="needs_ingredient_review", hits=[])
        if not ids or statuses != {"resolved"}:
            return None, SearchResult(resolution="unresolved", hits=[])
        rx = ids.pop()
    return rx, None


if __name__ == "__main__":
    import argparse

    from app.core.database import evidence_engine

    parser = argparse.ArgumentParser()
    parser.add_argument("query")
    parser.add_argument("--medication")
    parser.add_argument("--section")
    parser.add_argument("--top-k", type=int, default=10)
    with evidence_engine().connect() as connection:
        print(search(connection, **vars(parser.parse_args())).model_dump_json())
