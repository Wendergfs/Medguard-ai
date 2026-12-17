"""LangGraph pipeline with explicit partial coverage and source errors."""

from itertools import combinations
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.core.config import Settings
from app.core.util import utc_now
from app.services.graph import GraphStore
from app.services.intelligence import snapshot
from app.tools.evidence import DemoSources, LiveSources, verify
from app.tools.http import PublicHTTP, SourceError


class State(TypedDict, total=False):
    names: list[str]
    normalized: list[dict]
    topics: list[dict]
    errors: list[dict]
    steps: list[dict]
    result: dict


def run_research(names, settings: Settings, sources=None, graph=None, progress=None):
    owned_http = None
    if sources is None:
        if settings.medguard_mode == "demo":
            sources = DemoSources()
        else:
            owned_http = PublicHTTP(
                settings.source_timeout, settings.source_cache_seconds
            )
            sources = LiveSources(
                owned_http, settings.pubmed_email, settings.medguard_label_index
            )
    graph = graph or GraphStore(settings)
    step_names = ["normalize", "retrieve", "verify", "index", "report"]

    def track(state, step):
        if progress:
            progress(step, step_names.index(step) + 1, len(step_names))
        return state.get("steps", []) + [{"stage": step, "at": utc_now()}]

    def error(topic, exc):
        return {"topic": topic, "source": exc.source, "reason": exc.reason}

    def normalize(state):
        normalized, errors = [], []
        for name in state["names"]:
            try:
                normalized.append(sources.normalize(name))
            except SourceError as exc:
                normalized.append(
                    {"input": name, "status": "source_unavailable", "ingredients": []}
                )
                errors.append(error("normalization", exc))
        return {
            "normalized": normalized,
            "errors": errors,
            "steps": track(state, "normalize"),
        }

    def retrieve(state):
        ingredients = list(
            {
                i["rxcui"]: i for n in state["normalized"] for i in n["ingredients"]
            }.values()
        )
        errors = list(state["errors"])
        topics = []
        for ingredient in ingredients:
            tid = "label:" + ingredient["rxcui"]
            topic = {
                "id": tid,
                "title": ingredient["name"],
                "kind": "label",
                "ingredients": [ingredient],
                "references": [],
                "source_status": {},
            }
            for origin, fn in [
                (
                    "demo" if settings.medguard_mode == "demo" else "openFDA",
                    sources.labels,
                ),
                ("local_index", sources.local_labels),
            ]:
                if origin == "local_index" and not settings.medguard_label_index:
                    continue
                try:
                    records = fn(ingredient)
                    topic["references"].extend(records)
                    topic["source_status"][origin] = (
                        "references_returned" if records else "no_records_returned"
                    )
                except SourceError as exc:
                    errors.append(error(tid, exc))
                    topic["source_status"][origin] = "unavailable"
            topics.append(topic)
        for a, b in combinations(ingredients, 2):
            tid = "pair:" + ":".join(sorted([a["rxcui"], b["rxcui"]]))
            topic = {
                "id": tid,
                "kind": "literature",
                "title": a["name"] + " / " + b["name"],
                "ingredients": [a, b],
                "references": [],
                "source_status": {},
            }
            origin = "demo" if settings.medguard_mode == "demo" else "PubMed"
            try:
                topic["references"] = sources.literature(a, b)
                topic["source_status"][origin] = (
                    "references_returned"
                    if topic["references"]
                    else "no_records_returned"
                )
            except SourceError as exc:
                errors.append(error(tid, exc))
                topic["source_status"][origin] = "unavailable"
            topics.append(topic)
        return {"topics": topics, "errors": errors, "steps": track(state, "retrieve")}

    def validate(state):
        topics = []
        for item in state["topics"]:
            valid, rejected = verify(item["references"], settings.medguard_mode)
            topics.append({**item, "references": valid, "metadata_rejected": rejected})
        return {"topics": topics, "steps": track(state, "verify")}

    def index(state):
        topics, errors = [], list(state["errors"])
        for item in state["topics"]:
            topic = {**item, "graph_references": [], "graph_status": "disabled"}
            if graph.enabled:
                try:
                    refs = graph.index_and_retrieve(
                        topic["id"], topic["ingredients"], topic["references"]
                    )
                    topic["graph_references"], rejected = verify(
                        refs, settings.medguard_mode
                    )
                    topic["graph_metadata_rejected"] = rejected
                    topic["graph_status"] = "available"
                except Exception:
                    topic["graph_status"] = "unavailable"
                    errors.append(
                        {
                            "topic": topic["id"],
                            "source": "Neo4j",
                            "reason": "unavailable",
                        }
                    )
            topics.append(topic)
        return {"topics": topics, "errors": errors, "steps": track(state, "index")}

    def report(state):
        steps = track(state, "report")
        partial = (
            bool(state["errors"])
            or any(x["status"] != "resolved" for x in state["normalized"])
            or any(
                x["metadata_rejected"] or x.get("graph_metadata_rejected")
                for x in state["topics"]
            )
        )
        result = {
            "mode": settings.medguard_mode,
            "coverage": "partial" if partial else "workflow_completed",
            "normalized": state["normalized"],
            "topics": state["topics"],
            "errors": state["errors"],
            "steps": steps,
            "clinical_conclusion": None,
            "review_required": True,
            "limitations": [
                "Metadata discovery is not clinical evidence adjudication.",
                "A topic connection does not confirm a drug interaction.",
                "Missing references do not establish medication safety.",
                "Graph results may include previously indexed metadata.",
                "No dosage, treatment recommendations, or patient assessments.",
                "Demo records are synthetic; no real medication claim is represented.",
            ],
        }
        return {"result": snapshot(result)}

    builder = StateGraph(State)
    for name, fn in [
        ("normalize", normalize),
        ("retrieve", retrieve),
        ("verify", validate),
        ("index", index),
        ("report", report),
    ]:
        builder.add_node(name, fn)
    builder.add_edge(START, "normalize")
    for a, b in zip(step_names[:-1], step_names[1:], strict=True):
        builder.add_edge(a, b)
    builder.add_edge("report", END)
    try:
        return builder.compile().invoke({"names": names})["result"]
    finally:
        if owned_http:
            owned_http.close()
