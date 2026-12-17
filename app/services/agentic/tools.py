"""Agent tool registry (also exposed through the MCP-compatible endpoint).

Tools are plain, side-effect-free Python functions with JSON-serialisable
inputs and outputs. The LangGraph workflow calls them as a dedicated node and
the HTTP ``/mcp`` endpoint exposes the same catalogue over JSON-RPC.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.services.demo_data import demo_available, resolve_demo_terms
from app.services.retrieval.evidence_search import search_with_source

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "rxnorm_resolve",
        "description": (
            "Resolve medication input names to RxNorm concepts using the "
            "configured terminology source (database or offline demo fixture)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "medications": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                }
            },
            "required": ["medications"],
        },
    },
    {
        "name": "evidence_search",
        "description": (
            "Retrieve traceable medication evidence passages with metadata, "
            "citations and a lexical verification summary."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "medications": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                },
                "query": {"type": ["string", "null"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "match_all_medications": {"type": "boolean"},
            },
            "required": ["medications"],
        },
    },
    {
        "name": "coverage_summary",
        "description": "Summarise retrieval coverage and verification status.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "evidence_result": {"type": "object"},
            },
            "required": ["evidence_result"],
        },
    },
    {
        "name": "citation_format",
        "description": (
            "Build a numbered, source-traceable citation list from a retrieval "
            "result for use in grounded answers."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "evidence_result": {"type": "object"},
            },
            "required": ["evidence_result"],
        },
    },
]


def _rxnorm_resolve(arguments: dict[str, Any], session: Any = None) -> dict:
    medications = arguments.get("medications") or []
    if not isinstance(medications, list) or not medications:
        raise ValueError("medications must be a non-empty list of names.")
    if session is None:
        resolved = resolve_demo_terms([str(name) for name in medications])
        source = "demo_fixture" if demo_available() else "unknown"
    else:
        from sqlalchemy import func, select

        from app.models import Medication, MedicationTerm

        rows = session.execute(
            select(
                MedicationTerm.name,
                MedicationTerm.term_type,
                Medication.rxcui,
                Medication.preferred_name,
            )
            .join(Medication, Medication.rxcui == MedicationTerm.rxcui)
            .where(
                func.lower(func.trim(MedicationTerm.name)).in_(
                    [str(name).strip().casefold() for name in medications]
                )
            )
        ).all()
        resolved = [
            {
                "input": str(name),
                "status": "resolved"
                if any(
                    row[0].strip().casefold() == str(name).strip().casefold()
                    for row in rows
                )
                else "unresolved",
                "candidates": [
                    {
                        "rxcui": str(row[2]),
                        "preferred_name": row[3],
                        "matched_term": row[0],
                        "term_type": row[1],
                    }
                    for row in rows
                    if row[0].strip().casefold() == str(name).strip().casefold()
                ],
            }
            for name in medications
        ]
        source = "postgres_rxnorm"
    return {
        "tool": "rxnorm_resolve",
        "source": source,
        "resolved_medications": resolved,
    }


def _evidence_search(arguments: dict[str, Any], session: Any = None) -> dict:
    medications = arguments.get("medications") or []
    if not isinstance(medications, list) or not medications:
        raise ValueError("medications must be a non-empty list of names.")
    return search_with_source(
        session=session,
        medications=[str(name) for name in medications],
        query=arguments.get("query"),
        limit=int(arguments.get("limit", 10)),
        match_all_medications=bool(arguments.get("match_all_medications", False)),
    )


def _coverage_summary(arguments: dict[str, Any], session: Any = None) -> dict:
    result = arguments.get("evidence_result")
    if not isinstance(result, dict):
        raise ValueError("evidence_result must be an object.")
    evidence = result.get("evidence", [])
    verification = result.get("evidence_verification", {})
    return {
        "tool": "coverage_summary",
        "retrieval_status": result.get("retrieval_status"),
        "evidence_count": len(evidence),
        "resolved_count": sum(
            1
            for item in result.get("resolved_medications", [])
            if item.get("status") == "resolved"
        ),
        "unresolved_medications": verification.get("unresolved_medications", []),
        "verification_status": verification.get("status"),
        "requires_human_review": verification.get("requires_human_review", True),
    }


def _citation_format(arguments: dict[str, Any], session: Any = None) -> dict:
    result = arguments.get("evidence_result")
    if not isinstance(result, dict):
        raise ValueError("evidence_result must be an object.")
    citations = []
    for index, item in enumerate(result.get("evidence", []), start=1):
        citations.append(
            {
                "number": index,
                "source_record_id": item.get("source_record_id"),
                "citation_url": item.get("citation_url"),
                "effective_time": item.get("effective_time"),
                "version": item.get("version"),
                "excerpt": item.get("excerpt"),
            }
        )
    return {"tool": "citation_format", "citations": citations}


_HANDLERS: dict[str, Callable[[dict[str, Any], Any], dict]] = {
    "rxnorm_resolve": _rxnorm_resolve,
    "evidence_search": _evidence_search,
    "coverage_summary": _coverage_summary,
    "citation_format": _citation_format,
}


def list_tools() -> list[dict[str, Any]]:
    return [dict(tool) for tool in TOOL_DEFINITIONS]


def call_tool(
    name: str,
    arguments: dict[str, Any] | None = None,
    session: Any = None,
) -> dict:
    handler = _HANDLERS.get(name)
    if handler is None:
        raise KeyError(f"Unknown tool: {name}")
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object.")
    return handler(arguments, session)


__all__ = ["TOOL_DEFINITIONS", "call_tool", "list_tools"]
