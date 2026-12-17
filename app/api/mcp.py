"""HTTP transport for the MCP-compatible tool server."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.evidence import get_database_session
from app.mcp.server import SERVER_INFO, handle_request
from app.services.agentic.tools import list_tools

router = APIRouter(tags=["Tool calling / MCP"])


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: int | str | None = None
    method: str
    params: dict[str, Any] = {}


@router.post("/mcp")
def mcp_endpoint(
    request: JsonRpcRequest,
    session: Annotated[Session | None, Depends(get_database_session)],
) -> dict:
    if request.jsonrpc != "2.0":
        return {
            "jsonrpc": "2.0",
            "id": request.id,
            "error": {"code": -32600, "message": "Invalid JSON-RPC version"},
        }
    return handle_request(
        {"id": request.id, "method": request.method, "params": request.params},
        session,
    )


@router.get("/mcp/tools")
def mcp_tools() -> dict:
    return {
        "server": SERVER_INFO,
        "protocol_version": "2025-06-18",
        "transport": "HTTP JSON-RPC (POST /mcp)",
        "tools": list_tools(),
    }
