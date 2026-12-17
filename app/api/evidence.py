"""Authenticated read-only documentary endpoints."""

from functools import lru_cache

from fastapi import APIRouter, HTTPException

from app.core.database import evidence_engine
from app.services.bge import MODEL, REV, TokenLimit
from app.services.dense import manifest, store
from app.services.grounded import answer
from app.services.hybrid import Request, retrieve
from app.services.retrieval import SearchResult
from app.services.sync import sync

router = APIRouter(prefix="/api/v2/evidence", tags=["Evidence"])


@lru_cache
def database():
    return evidence_engine().execution_options(isolation_level="REPEATABLE READ")


@router.post("/search")
def evidence(payload: Request) -> SearchResult:
    try:
        with database().connect() as c:
            return retrieve(c, payload)
    except TokenLimit as exc:
        raise HTTPException(422, "Query exceeds BGE token limit") from exc
    except Exception as exc:
        raise HTTPException(503, "Evidence retrieval unavailable") from exc


@router.post("/answer")
def grounded(payload: Request):
    return answer(payload.query, evidence(payload))


@router.get("/index")
def health():
    try:
        with database().connect() as c:
            status = sync(c, store(), check=True)
            return dict(
                status,
                snapshot=manifest(c)[0],
                source="corpus.postgresql",
                embedding=MODEL + "@" + REV,
                synchronized=not (status["pending"] or status["stale"]),
            )
    except Exception as exc:
        raise HTTPException(503, "Index busy or unavailable") from exc
