import logging
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import frontend
from app.api.evidence import router as evidence_router
from app.api.routes import authenticate, router
from app.api.rxnorm import router as rxnorm_router
from app.core.config import Settings
from app.services.graph import GraphStore
from app.services.store import Store
from app.services.worker import start_worker

VERSION = "4.0.0"
WEB = Path(frontend.__file__).resolve().parent


def create_app(settings: Settings | None = None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        logging.basicConfig(
            level=getattr(logging, settings.log_level.upper(), logging.INFO)
        )
        worker = None
        if settings.medguard_worker_enabled and settings.configured:
            worker = start_worker(app.state.store, settings)
        try:
            yield
        finally:
            if worker:
                worker[0].set()
                worker[1].join(timeout=3)

    app = FastAPI(
        title=settings.app_name,
        version=VERSION,
        description="Academic medication research and reference discovery.",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.store = Store(settings.medguard_db_path, settings.medguard_queue_limit)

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
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/", tags=["System"])
    def root():
        return {"name": settings.app_name, "version": VERSION, "status": "running"}

    @app.get("/health", tags=["System"])
    def health():
        return {"status": "ok", "service": "medguard-ai", "version": VERSION}

    @app.get("/ready", tags=["System"])
    def readiness():
        if not settings.configured:
            return JSONResponse(
                {"status": "not_ready", "authentication": "not_configured"},
                status_code=503,
            )
        try:
            app.state.store.metrics()
        except Exception:
            return JSONResponse(
                {"status": "not_ready", "storage": "unavailable"}, status_code=503
            )
        graph_status = GraphStore(settings).ready()
        payload = {
            "status": "not_ready" if graph_status == "unavailable" else "ready",
            "storage": "available",
            "neo4j": graph_status,
            "mode": settings.medguard_mode,
        }
        if graph_status == "unavailable":
            return JSONResponse(payload, status_code=503)
        return payload

    @app.get("/workspace", include_in_schema=False)
    def workspace():
        return FileResponse(WEB / "index.html")

    app.include_router(router)
    app.include_router(evidence_router, dependencies=[Depends(authenticate)])
    app.include_router(rxnorm_router, dependencies=[Depends(authenticate)])
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")
    return app


app = create_app()
