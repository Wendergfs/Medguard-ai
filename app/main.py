"""MedGuard AI application entry point.

Serves the JSON API, the FastAPI documentation, the MCP tool endpoint and the
responsive web workspace from a single FastAPI process.
"""

from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import frontend
from app.api.analysis import router as analysis_router
from app.api.evidence import router as evidence_router
from app.api.mcp import router as mcp_router
from app.api.rag import router as rag_router
from app.api.system import router as system_router
from app.core.config import get_settings
from app.core.data_source import data_source_status

VERSION = "0.2.0"
WEB = Path(frontend.__file__).resolve().parent
settings = get_settings()

app = FastAPI(
    title="MedGuard AI",
    description=(
        "Evidence-grounded medication research: hybrid retrieval, LangGraph "
        "workflow, grounded RAG answers with citations, MCP tool calling, "
        "benchmarking and a web workspace. Research use only."
    ),
    version=VERSION,
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Request-ID"] = str(uuid4())
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if not request.url.path.startswith(("/docs", "/redoc")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
        )
    if request.url.path.startswith(("/api/", "/rag/", "/mcp")):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(evidence_router)
app.include_router(analysis_router)
app.include_router(rag_router)
app.include_router(mcp_router)
app.include_router(system_router)


@app.get("/", tags=["System"])
async def root(request: Request):
    """JSON for API clients; the view chooser for browsers."""
    if "text/html" in request.headers.get("accept", ""):
        return FileResponse(WEB / "chooser.html")
    return {
        "name": settings.app_name,
        "version": VERSION,
        "status": "running",
        "home": "/home",
        "user_app": "/app",
        "workspace": "/workspace",
    }


@app.get("/health", tags=["System"])
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "medguard-ai",
        "version": VERSION,
    }


@app.get("/ready", tags=["System"])
async def readiness() -> JSONResponse:
    source = data_source_status()
    payload = {
        "status": "ready" if source["active"] in {"demo", "database"} else "not_ready",
        "data_source": source["active"],
        "database_available": source["database_reachable"],
        "version": VERSION,
    }
    return JSONResponse(payload)


@app.get("/home", include_in_schema=False)
def home() -> FileResponse:
    """Entry page: choose the simple user app or the research workspace."""
    return FileResponse(WEB / "chooser.html")


@app.get("/app", include_in_schema=False)
def user_app() -> FileResponse:
    """Minimal end-user interface for asking questions and reading sources."""
    return FileResponse(WEB / "user.html")


@app.get("/workspace", include_in_schema=False)
def workspace() -> FileResponse:
    return FileResponse(WEB / "index.html")


app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")
