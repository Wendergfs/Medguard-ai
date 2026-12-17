import math
import re
from collections import Counter

from app.core.util import digest, utc_now


def snapshot(report):
    captured = utc_now()
    refs = {}
    for topic in report["topics"]:
        for scope in ("references", "graph_references"):
            for item in topic.get(scope, []):
                key = item["key"]
                if key not in refs:
                    metadata = {
                        k: item.get(k)
                        for k in (
                            "key",
                            "source",
                            "identifier",
                            "title",
                            "date",
                            "url",
                            "journal",
                            "publication_types",
                            "synthetic",
                        )
                    }
                    refs[key] = {
                        **item,
                        "metadata_sha256": digest(metadata),
                        "topics": [],
                        "current_result": False,
                    }
                if topic["id"] not in refs[key]["topics"]:
                    refs[key]["topics"].append(topic["id"])
                if scope == "references":
                    refs[key]["current_result"] = True

    result = {
        "schema_version": "3.0",
        "captured_at": captured,
        "mode": report["mode"],
        "workflow": report,
        "references": list(refs.values()),
        "integrity_note": "Fingerprints cover captured metadata, not clinical truth.",
    }
    result["snapshot_sha256"] = digest(result)
    return result


def tokens(text):
    return re.findall(r"[a-z0-9]+", str(text).lower())


def rank(report, query, limit=20):
    """TF-IDF metadata relevance with graph context; no clinical scoring."""
    refs = report["references"]
    topics = {t["id"]: t["title"] for t in report["workflow"]["topics"]}
    documents = [
        Counter(
            tokens(
                " ".join(
                    [
                        ref["title"],
                        ref["source"],
                        ref.get("journal") or "",
                        " ".join(topics.get(i, "") for i in ref["topics"]),
                    ]
                )
            )
        )
        for ref in refs
    ]
    if not documents:
        return []
    df = Counter()
    for doc in documents:
        df.update(doc.keys())

    def vector(counts):
        return {
            word: count * (math.log((len(documents) + 1) / (df[word] + 1)) + 1)
            for word, count in counts.items()
        }

    def cosine(a, b):
        norm = math.sqrt(
            sum(x * x for x in a.values()) * sum(x * x for x in b.values())
        )
        return sum(x * b.get(k, 0) for k, x in a.items()) / norm if norm else 0

    q = vector(Counter(tokens(query)))
    out = []
    for ref, doc in zip(refs, documents, strict=True):
        score = cosine(q, vector(doc))
        if score > 0:
            out.append({**ref, "metadata_relevance": round(score, 4)})
    return sorted(out, key=lambda x: (-x["metadata_relevance"], x["key"]))[:limit]


def graph_projection(report):
    nodes, edges = {}, set()
    for topic in report["workflow"]["topics"]:
        tid = "topic:" + topic["id"]
        nodes[tid] = {"id": tid, "label": topic["title"], "type": "Topic"}
        for ingredient in topic["ingredients"]:
            nid = "ingredient:" + ingredient["rxcui"]
            nodes[nid] = {"id": nid, "label": ingredient["name"], "type": "Ingredient"}
            edges.add((tid, nid, "COVERS"))
        for scope, relation in [
            ("references", "RETURNED_REFERENCE"),
            ("graph_references", "INDEXED_REFERENCE"),
        ]:
            for ref in topic.get(scope, []):
                nid = "reference:" + ref["key"]
                nodes[nid] = {"id": nid, "label": ref["title"], "type": "Reference"}
                edges.add((tid, nid, relation))
    return {
        "nodes": list(nodes.values()),
        "edges": [
            {"source": a, "target": b, "relationship": r} for a, b, r in sorted(edges)
        ],
        "scope": "Bibliographic relationships, not confirmed drug interactions",
    }


def csv_cell(value):
    s = str(value if value is not None else "")
    if s.lstrip().startswith(("=", "+", "-", "@")) or s.startswith(("\t", "\r", "\n")):
        return "'" + s
    return s
