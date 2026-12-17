"""Explicit real-source regression for the archived Phase 2 corpus only."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter

from sqlalchemy import text

from app.core.database import evidence_engine
from app.ingestion.document import build
from app.ingestion.source import FDA, sha
from app.services.retrieval import SEARCH, search

CASES = [
    ("interaction", "bleeding", "drug_interactions", "warfarin sodium"),
    ("contra", "hypersensitivity", "contraindications", None),
    ("warning", "bleeding", "boxed_warning", None),
    ("dosage", "dose", "dosage_and_administration", None),
    ("renal", "renal impairment", None, None),
    ("pregnancy", "pregnancy", "pregnancy", None),
    ("geriatrics", "elderly", "geriatric_use", None),
    ("ambiguity", "renal", None, "metformin hydrochloride"),
    ("empty", "zzzxnomatchq", None, None),
]
REVIEWED = [
    "a4f711c29956",
    "f98a1bffd25b",
    "0c76e0e42f8c",
    "c65b67e9657f",
    "4d31306dfb1f",
    "185e9eb30453",
    "21bb3f117d5e",
]


def verify(c, h):
    v = (
        c.execute(
            text("""SELECT v.*, r.manifest FROM corpus.versions v
        JOIN corpus.runs r USING(rid) WHERE v.vid=:vid"""),
            dict(vid=h.vid),
        )
        .mappings()
        .one()
    )
    raw = (Path("data") / v["raw_path"]).read_bytes()
    if sha(raw) != v["raw_sha"] or v["manifest"]["source"] != FDA:
        raise ValueError("Raw source mismatch")
    record = json.loads(raw)["results"][v["ordinal"]]
    doc = build(
        record,
        dict(path=v["raw_path"], sha256=v["raw_sha"], retrieved=v["retrieved"]),
        v["ordinal"],
        v["manifest"]["config"],
    )
    if (h.doc, h.vid, h.url) != (doc["doc"], doc["vid"], doc["url"]) or not any(
        (h.pid, h.checksum, h.section, h.body)
        == (p["pid"], p["checksum"], p["section"], p["body"])
        for p in doc["parts"]
    ):
        raise ValueError("Provenance mismatch")


def main():
    with evidence_engine().connect() as c:
        c.execute(text("SET TRANSACTION READ ONLY"))
        print("source=corpus.postgresql / openFDA")
        for i, (name, q, s, m) in enumerate(CASES):
            times = []
            for _ in range(6):
                start = perf_counter()
                result = search(c, q, section=s, medication=m, top_k=5)
                times.append((perf_counter() - start) * 1000)
            if i < len(REVIEWED):
                if len(result.hits) != 5 or not result.hits[0].pid.startswith(
                    REVIEWED[i]
                ):
                    raise ValueError("Review ranking change: " + name)
            elif result.hits or (
                name == "ambiguity" and result.resolution != "ambiguous"
            ):
                raise ValueError(name)
            for h in result.hits:
                verify(c, h)
            print(
                name,
                len(result.hits),
                result.resolution,
                round(median(times[1:]), 2),
                result.hits[0].url if result.hits else "",
            )
            if name in ("renal", "interaction"):
                rx = result.hits[0].ingredient_rxcuis[0] if m else None
                plan = c.execute(
                    text("EXPLAIN (ANALYZE, BUFFERS) " + SEARCH),
                    dict(query=q, k=5, section=s, rx=rx),
                )
                for (line,) in plan:
                    if "Scan" in line or "Execution Time" in line:
                        print(line.strip())


if __name__ == "__main__":
    main()
