from __future__ import annotations

from typing import TypedDict

from sqlalchemy.orm import Session

from app.services.retrieval.evidence_retriever import search_evidence


class EvidenceWorkflowState(TypedDict):
    medications: list[str]
    query: str | None
    active_query: str | None
    limit: int
    match_all_medications: bool
    retrieval_attempts: int
    retry_count: int
    evidence_result: dict
    route: str
    report: dict


def build_evidence_workflow(session: Session):
    """Build a bounded retrieval, verification, and abstention workflow."""
    from langgraph.graph import END, START, StateGraph

    def retrieve_node(state: EvidenceWorkflowState) -> dict:
        result = search_evidence(
            session=session,
            medications=state["medications"],
            query=state["active_query"],
            limit=state["limit"],
            match_all_medications=state["match_all_medications"],
        )
        return {
            "evidence_result": result,
            "retrieval_attempts": state["retrieval_attempts"] + 1,
        }

    def verify_node(state: EvidenceWorkflowState) -> dict:
        result = state["evidence_result"]
        verification = result.get("evidence_verification", {})
        verification_status = verification.get("status")

        if verification_status == "incomplete_medication_resolution":
            route = "abstain"
        elif (
            result.get("retrieval_status") == "no_evidence_found"
            and state["active_query"]
            and state["retry_count"] == 0
        ):
            route = "broaden_search"
        elif verification_status in {
            "direct_pair_evidence_requires_review",
            "class_level_evidence_requires_review",
            "co_mention_evidence_requires_review",
            "single_medication_evidence_requires_review",
            "potentially_conflicting_evidence_requires_review",
        }:
            route = "report"
        else:
            route = "abstain"

        return {"route": route}

    def broaden_search_node(state: EvidenceWorkflowState) -> dict:
        # One bounded retry drops only the lexical query. Medication and
        # match-all filters remain in force, so the evidence scope is preserved.
        result = search_evidence(
            session=session,
            medications=state["medications"],
            query=None,
            limit=state["limit"],
            match_all_medications=state["match_all_medications"],
        )
        return {
            "active_query": None,
            "retry_count": state["retry_count"] + 1,
            "retrieval_attempts": state["retrieval_attempts"] + 1,
            "evidence_result": result,
        }

    def report_node(state: EvidenceWorkflowState) -> dict:
        result = dict(state["evidence_result"])
        result["query"] = state["query"]
        result["analysis_status"] = "candidate_evidence_for_human_review"
        verification_status = result.get(
            "evidence_verification", {}
        ).get("status")
        if (
            verification_status
            == "potentially_conflicting_evidence_requires_review"
        ):
            result["message"] = (
                "Retrieved passages contain a possible lexical conflict. "
                "Human review is required; this workflow does not make a "
                "patient-specific clinical conclusion."
            )
        else:
            result["message"] = (
                "FDA label evidence was retrieved and passed the coverage "
                "checks. Human review is required; this workflow does not "
                "make a patient-specific clinical conclusion."
            )
        steps = ["retrieve", "verify"]
        if state["retry_count"]:
            steps.extend(["broaden_search", "retrieve", "verify"])
        steps.append("report")
        result["workflow"] = {
            "steps": steps,
            "retrieval_attempts": state["retrieval_attempts"],
            "query_broadened": state["retry_count"] > 0,
        }
        return {"report": result}

    def abstain_node(state: EvidenceWorkflowState) -> dict:
        result = dict(state["evidence_result"])
        verification_status = result.get(
            "evidence_verification", {}
        ).get("status")
        if verification_status == "incomplete_medication_resolution":
            analysis_status = "incomplete_medication_resolution"
            message = (
                "At least one medication could not be normalized. "
                "No clinical conclusion was generated."
            )
        else:
            analysis_status = "insufficient_evidence"
            message = (
                "The retrieved sources did not provide sufficient evidence "
                "for this request. No clinical conclusion was generated."
            )

        result["query"] = state["query"]
        result["analysis_status"] = analysis_status
        result["message"] = message
        steps = ["retrieve", "verify"]
        if state["retry_count"]:
            steps.extend(["broaden_search", "retrieve", "verify"])
        steps.append("abstain")
        result["workflow"] = {
            "steps": steps,
            "retrieval_attempts": state["retrieval_attempts"],
            "query_broadened": state["retry_count"] > 0,
        }
        return {"report": result}

    def route_after_verification(state: EvidenceWorkflowState) -> str:
        return state["route"]

    graph = StateGraph(EvidenceWorkflowState)
    graph.add_node("retrieve", retrieve_node)
    graph.add_node("verify", verify_node)
    graph.add_node("broaden_search", broaden_search_node)
    graph.add_node("report", report_node)
    graph.add_node("abstain", abstain_node)
    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "verify")
    graph.add_conditional_edges(
        "verify",
        route_after_verification,
        {
            "broaden_search": "broaden_search",
            "report": "report",
            "abstain": "abstain",
        },
    )
    graph.add_edge("broaden_search", "verify")
    graph.add_edge("report", END)
    graph.add_edge("abstain", END)
    return graph.compile()


def run_evidence_workflow(
    session: Session,
    medications: list[str],
    query: str | None = None,
    limit: int = 10,
    match_all_medications: bool = False,
) -> dict:
    graph = build_evidence_workflow(session)
    result = graph.invoke(
        {
            "medications": medications,
            "query": query,
            "active_query": query,
            "limit": limit,
            "match_all_medications": match_all_medications,
            "retrieval_attempts": 0,
            "retry_count": 0,
            "evidence_result": {},
            "route": "",
            "report": {},
        }
    )
    return result["report"]
