"""System status and benchmarking endpoints used by the web workspace."""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import llm_status
from app.core.data_source import data_source_status
from app.services.agentic.tools import list_tools
from app.services.retrieval.qdrant_store import qdrant_settings

router = APIRouter(prefix="/api", tags=["Workspace system"])


class BenchmarkRequest(BaseModel):
    suite: str = "all"


@router.get("/status")
def workspace_status() -> dict:
    url, collection, model = qdrant_settings()
    return {
        "name": "MedGuard AI",
        "version": "0.2.0",
        "framework": "LangGraph",
        "data_source": data_source_status(),
        "qdrant": {
            "configured": bool(url),
            "collection": collection,
            "embedding_model": model,
        },
        "llm": llm_status(),
        "tools": {"count": len(list_tools()), "mcp_endpoint": "/mcp"},
        "features": [
            "Document management (RAG, metadata, citations, documentation)",
            "Tool calling / MCP",
            "LangGraph framework",
            "Retrieval and generation benchmarking",
            "Web interface",
        ],
        "scope": "Academic research prototype. Not a medical device.",
    }


@router.post("/benchmark")
def run_benchmark_endpoint(request: BenchmarkRequest) -> dict:
    from app.services.evaluation.benchmark import run_benchmark

    return run_benchmark(request.suite)
