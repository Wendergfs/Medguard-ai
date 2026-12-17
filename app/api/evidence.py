from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.services.retrieval.evidence_retriever import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    MAX_MEDICATIONS,
    MAX_QUERY_LENGTH,
    EvidenceDatabaseError,
    search_evidence,
)


router = APIRouter(prefix="/evidence", tags=["Evidence retrieval"])


class EvidenceSearchRequest(BaseModel):
    medications: list[str] = Field(min_length=1, max_length=MAX_MEDICATIONS)
    query: str | None = Field(default=None, max_length=MAX_QUERY_LENGTH)
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)
    match_all_medications: bool = False

    @field_validator("medications")
    @classmethod
    def validate_medications(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("Medication names must not be empty.")
        return cleaned

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


def get_database_session():
    try:
        from app.core.database import SessionLocal
    except ValueError as error:
        raise HTTPException(
            status_code=503,
            detail="Evidence retrieval is unavailable: DATABASE_URL is not configured.",
        ) from error

    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@router.post("/search")
def retrieve_evidence(
    request: EvidenceSearchRequest,
    session: Annotated[Session, Depends(get_database_session)],
) -> dict:
    try:
        return search_evidence(
            session=session,
            medications=request.medications,
            query=request.query,
            limit=request.limit,
            match_all_medications=request.match_all_medications,
        )
    except EvidenceDatabaseError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
