"""Source-agnostic evidence search used by the API and the agent workflow."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.services.demo_data import search_demo_evidence
from app.services.retrieval.evidence_retriever import (
    DEFAULT_LIMIT,
    search_evidence,
)


def search_with_source(
    session: Session | None,
    medications: list[str],
    query: str | None = None,
    limit: int = DEFAULT_LIMIT,
    match_all_medications: bool = False,
) -> dict:
    """Search PostgreSQL/Qdrant, or the offline demo fixture when unconfigured."""
    if session is None:
        return search_demo_evidence(
            medications=medications,
            query=query,
            limit=limit,
            match_all_medications=match_all_medications,
        )
    return search_evidence(
        session=session,
        medications=medications,
        query=query,
        limit=limit,
        match_all_medications=match_all_medications,
    )
