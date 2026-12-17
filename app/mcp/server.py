"""Minimal JSON-RPC 2.0 MCP tool server.

Implements the MCP methods used by tool-calling clients (``initialize``,
``tools/list``, ``tools/call``, ``ping``) without adding a vendor SDK. The tool
catalogue is the same registry used by the LangGraph workflow, so MCP clients
and the agent call identical functions.
"""

from __future__ import annotations

from typing import Any

from app.services.agentic.tools import call_tool, list_tools

PROTOCOL_VERSION = "2025-06-18"
SERVER_INFO = {"name": "medguard-ai", "version": "0.2.0"}


def handle_request(request: dict[str, Any], session: Any = None) -> dict[str, Any]:
    request_id = request.get("id")
    method = request.get("method")
    params = request.get("params") or {}

    def result(payload: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": payload}

    def error(code: int, message: str) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message},
        }

    if method == "initialize":
        return result(
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            }
        )
    if method in {"notifications/initialized", "initialized"}:
        return result({})
    if method == "ping":
        return result({})
    if method == "tools/list":
        return result({"tools": list_tools()})
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            tool_result = call_tool(name, arguments, session)
        except (KeyError, ValueError) as error:
            return error(-32602, str(error))
        except Exception as error:
            return error(-32603, f"Tool execution failed: {error}")
        return result(
            {
                "content": [
                    {
                        "type": "text",
                        "text": _compact_json(tool_result),
                    }
                ],
                "structuredContent": tool_result,
                "isError": False,
            }
        )
    return error(-32601, f"Method not found: {method}")


def _compact_json(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False, default=str)


__all__ = ["handle_request"]
