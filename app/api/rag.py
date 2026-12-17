"""RAG query and tool-catalogue endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.evidence import get_database_session
from app.services.agentic.tools import call_tool, list_tools
from app.services.rag.generator import generate_grounded_answer
from app.services.retrieval.evidence_retriever import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    MAX_MEDICATIONS,
    MAX_QUERY_LENGTH,
    EvidenceDatabaseError,
)
from app.services.retrieval.evidence_search import search_with_source

router = APIRouter(prefix="/rag", tags=["RAG generation"])


class RagRequest(BaseModel):
    medications: list[str] = Field(min_length=1, max_length=MAX_MEDICATIONS)
    query: str | None = Field(default=None, max_length=MAX_QUERY_LENGTH)
    limit: int = Field(default=DEFAULT_LIMIT, ge=1, le=MAX_LIMIT)
    match_all_medications: bool = False

    @field_validator("medications")
    @classmethod
    def clean_medications(cls, values: list[str]) -> list[str]:
        cleaned = [value.strip() for value in values]
        if any(not value for value in cleaned):
            raise ValueError("Medication names must not be empty.")
        return cleaned


class ToolCallRequest(BaseModel):
    name: str = Field(min_length=1)
    arguments: dict = Field(default_factory=dict)


@router.post("/query")
def rag_query(
    request: RagRequest,
    session: Annotated[Session | None, Depends(get_database_session)],
) -> dict:
    """Retrieve evidence, call tools, then generate a cited, grounded answer."""
    try:
        result = search_with_source(
            session=session,
            medications=request.medications,
            query=request.query,
            limit=request.limit,
            match_all_medications=request.match_all_medications,
        )
    except EvidenceDatabaseError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error

    tool_results = {
        "coverage_summary": call_tool(
            "coverage_summary", {"evidence_result": result}, session
        ),
        "citation_format": call_tool(
            "citation_format", {"evidence_result": result}, session
        ),
    }
    generation = generate_grounded_answer(request.medications, request.query, result)
    return {
        "query": request.query,
        "medications": request.medications,
        "generation": generation,
        "evidence_verification": result.get("evidence_verification", {}),
        "retrieval_metadata": result.get("retrieval_metadata", {}),
        "evidence": result.get("evidence", []),
        "resolved_medications": result.get("resolved_medications", []),
        "tool_results": tool_results,
        "workflow": {
            "framework": "LangGraph",
            "steps": [
                "retrieve",
                "use_tools",
                "verify",
                "generate" if not generation["abstained"] else "abstain",
            ],
        },
        "disclaimer": (
            "Research use only. No clinical conclusion or patient-specific "
            "recommendation is provided."
        ),
    }


@router.get("/tools")
def tools_catalogue() -> dict:
    return {
        "count": len(list_tools()),
        "tools": list_tools(),
        "mcp_endpoint": "/mcp",
        "protocol": "MCP-compatible JSON-RPC 2.0",
    }


@router.post("/tools/call")
def tool_invocation(
    request: ToolCallRequest,
    session: Annotated[Session | None, Depends(get_database_session)],
) -> dict:
    try:
        return call_tool(request.name, request.arguments, session)
    except KeyError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except EvidenceDatabaseError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
