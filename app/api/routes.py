import csv
import hmac
import io
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader

from app.models.research import ResearchRequest, ReviewRequest, SearchRequest
from app.services.graph import GraphStore
from app.services.intelligence import csv_cell, graph_projection, rank
from app.services.store import Conflict, QueueFull

key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def authenticate(request: Request, key: Annotated[str | None, Depends(key_header)]):
    settings = request.app.state.settings
    if not settings.configured:
        raise HTTPException(503, "Workspace authentication is not configured.")
    if not hmac.compare_digest(
        settings.medguard_api_key.get_secret_value().encode(), (key or "").encode()
    ):
        raise HTTPException(401, "Invalid workspace API key.")


router = APIRouter(
    prefix="/api/v2", dependencies=[Depends(authenticate)], tags=["Research"]
)


def get_job(request, identifier, completed=False):
    try:
        item = request.app.state.store.get(str(identifier))
    except KeyError as exc:
        raise HTTPException(404, "Research session not found.") from exc
    if completed and item["status"] != "completed":
        raise HTTPException(409, "Research job is not completed.")
    return item


@router.get("/status")
def status(request: Request):
    return {
        "mode": request.app.state.settings.medguard_mode,
        "jobs": request.app.state.store.metrics(),
        "neo4j": GraphStore(request.app.state.settings).ready(),
        "scope": "Academic reference research only",
    }


@router.post("/sessions", status_code=202)
def create_session(payload: ResearchRequest, request: Request):
    try:
        jid = request.app.state.store.enqueue(
            payload.names, request.app.state.settings.medguard_mode
        )
    except QueueFull as exc:
        raise HTTPException(429, str(exc)) from exc
    return {"id": jid, "status": "queued"}


@router.get("/sessions")
def list_sessions(
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=10000)] = 0,
):
    return request.app.state.store.list(limit, offset)


@router.get("/sessions/{identifier}")
def session(identifier: UUID, request: Request):
    return get_job(request, identifier)


@router.post("/sessions/{identifier}/search")
def search(identifier: UUID, payload: SearchRequest, request: Request):
    item = get_job(request, identifier, completed=True)
    return {
        "results": rank(item["report"], payload.query),
        "score_type": "Metadata relevance; not clinical evidence strength.",
    }


@router.get("/sessions/{identifier}/graph")
def graph(identifier: UUID, request: Request):
    return graph_projection(get_job(request, identifier, completed=True)["report"])


@router.put("/sessions/{identifier}/review")
def review(identifier: UUID, payload: ReviewRequest, request: Request):
    try:
        request.app.state.store.review(
            str(identifier), payload.reference_key, payload.decision
        )
    except KeyError as exc:
        raise HTTPException(404, "Research session not found.") from exc
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": "recorded", "scope": "Bibliographic selection only"}


@router.post("/sessions/{identifier}/cancel")
def cancel(identifier: UUID, request: Request):
    try:
        request.app.state.store.cancel(str(identifier))
    except KeyError as exc:
        raise HTTPException(404, "Research session not found.") from exc
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": "cancelled"}


@router.delete("/sessions/{identifier}", status_code=204)
def delete(identifier: UUID, request: Request):
    try:
        request.app.state.store.delete(str(identifier))
    except KeyError as exc:
        raise HTTPException(404, "Research session not found.") from exc
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return Response(status_code=204)


@router.get("/sessions/{identifier}/export/json")
def export_json(identifier: UUID, request: Request):
    return JSONResponse(
        get_job(request, identifier, completed=True),
        headers={
            "Content-Disposition": f'attachment; filename="medguard-{identifier}.json"'
        },
    )


@router.get("/sessions/{identifier}/export/csv")
def export_csv(identifier: UUID, request: Request):
    item = get_job(request, identifier, completed=True)
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow(
        [
            "mode",
            "source",
            "identifier",
            "title",
            "date",
            "url",
            "metadata_sha256",
            "current_result",
            "review",
        ]
    )
    for ref in item["report"]["references"]:
        review_entry = item["reviews"].get(ref["key"], {})
        writer.writerow(
            csv_cell(x)
            for x in [
                item["mode"],
                ref["source"],
                ref["identifier"],
                ref["title"],
                ref.get("date"),
                ref.get("url"),
                ref["metadata_sha256"],
                ref["current_result"],
                review_entry.get("decision", "unreviewed"),
            ]
        )
    return Response(
        output.getvalue(),
        media_type="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename="medguard-{identifier}.csv"'
        },
    )
