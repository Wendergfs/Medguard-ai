"""Canonical rank fusion adapted from Rayen 399bca9."""

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import SQLAlchemyError

from app.services.bge import MODEL, REV, TokenLimit
from app.services.dense import dense, manifest
from app.services.retrieval import Mode, SearchResult, resolve, search
from app.services.vectors import NAME


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=1500)
    mode: Mode = "hybrid_rrf"
    medication: str | None = Field(None, min_length=1, max_length=200)
    section: str | None = Field(None, min_length=1, max_length=100)
    top_k: int = Field(10, ge=1, le=100)
    lexical_depth: int = Field(20, ge=1, le=100)
    dense_depth: int = Field(20, ge=1, le=100)
    constant: int = Field(60, ge=1, le=10000)


def fuse(lexical, semantic, k=60):
    if k < 1:
        raise ValueError("Invalid RRF constant")
    candidates = {}
    ranks = {}
    for prefix, items in (("lexical", lexical), ("dense", semantic)):
        seen = set()
        for h in items:
            if h.pid in seen:
                continue
            seen.add(h.pid)
            candidates[h.pid] = h
            row = ranks.setdefault(h.pid, {})
            row[prefix + "_rank"] = len(seen)
            row["lexical_score" if prefix == "lexical" else "similarity"] = h.score
    result = []
    for pid, h in candidates.items():
        fields = ranks[pid]
        score = sum(
            1 / (k + rank) for key, rank in fields.items() if key.endswith("_rank")
        )
        result.append(
            h.model_copy(update=dict(fields, method="hybrid_rrf", score=score))
        )
    return sorted(result, key=lambda h: (-h.score, h.pid))


def retrieve(c, r: Request):
    snapshot = manifest(c)[0]
    rx, blocked = resolve(c, r.medication)
    if blocked:
        return blocked.model_copy(update=dict(snapshot=snapshot, mode=r.mode))
    mode = r.mode
    degraded = None
    lex = []
    sem = []
    if mode != "qdrant_dense":
        try:
            with c.begin_nested():
                rows = search(
                    c,
                    r.query,
                    medication=r.medication,
                    section=r.section,
                    top_k=r.top_k if mode == "postgres_fts" else r.lexical_depth,
                ).hits
                lex = [
                    h.model_copy(update=dict(lexical_rank=i, lexical_score=h.score))
                    for i, h in enumerate(rows, 1)
                ]
        except SQLAlchemyError:
            if mode != "hybrid_rrf":
                raise
            degraded = "fts_unavailable"
            mode = "qdrant_dense"
    if mode != "postgres_fts":
        try:
            sem = dense(
                c,
                r.query,
                rx,
                r.section,
                r.top_k if mode == "qdrant_dense" else r.dense_depth,
            )
        except (SQLAlchemyError, TokenLimit):
            raise
        except Exception as exc:
            if mode != "hybrid_rrf":
                raise RuntimeError("Dense unavailable") from exc
            degraded = "dense_unavailable"
            mode = "postgres_fts"
    hits = fuse(lex, sem, r.constant) if mode == "hybrid_rrf" else lex or sem
    return SearchResult(
        hits=hits[: r.top_k],
        resolution="resolved" if rx else "unfiltered",
        mode=mode,
        snapshot=snapshot,
        degraded=degraded,
        embedding=MODEL + "@" + REV if mode != "postgres_fts" else None,
        collection=NAME if mode != "postgres_fts" else None,
    )
