import statistics
import time
from collections import Counter

from app.core.database import evidence_engine
from app.core.util import utc_now
from app.services.rxnorm_service import RxNormService
from app.tools.http import PublicHTTP

from .document import build, normalize
from .source import records, save
from .store import error, persist, register


def process(root, run):
    engine = evidence_engine()
    start = time.monotonic()
    db_time = 0.0
    counts = Counter(
        dict(
            NEW=0,
            UPDATED=0,
            UNCHANGED=0,
            SUPERSEDED=0,
            FAILED=0,
            retired=0,
            duplicate_records=0,
            duplicate_passages=0,
            generated=0,
        )
    )
    missing = Counter()
    sections = Counter()
    docs = Counter()
    seen = set()
    passage_hashes = set()
    first_seen = set()
    counts["repeated_texts"] = 0
    counts["inserted_passages"] = 0
    lengths = []
    http = PublicHTTP(timeout=run["config"]["timeout"])
    rx = RxNormService(http)
    cache = run["normalization"]
    if run.get("errors"):
        run.setdefault("previous_errors", []).extend(run["errors"])
    run["errors"] = []
    run["covered_names"] = sorted({p["name"] for p in run["pages"] if p["count"]})
    run["api_failures"] = len(run["failures"])
    register(engine, run)
    try:
        for row, page, n in records(root, run):
            try:
                doc = build(row, page, n, run["config"])
                if doc["vid"] in seen:
                    first_seen.add(page["name"])
                    counts["duplicate_records"] += 1
                    continue
                meta = doc["meta"]
                names = [
                    name
                    for field in ("generic_name", "brand_name", "substance_name")
                    for name in meta[field] or []
                ]
                doc["terms"] = normalize(names, rx, cache)
                save(root / "manifests" / (run["id"] + ".json"), run)
                before = time.monotonic()
                with engine.begin() as c:
                    state, retired = persist(c, run["id"], doc)
                db_time += time.monotonic() - before
            except Exception as exc:
                location = page["path"] + "#" + str(n)
                reason = type(exc).__name__
                if type(exc) is ValueError and str(exc) in (
                    "No usable sections",
                    "Invalid section type",
                ):
                    reason = str(exc)
                error(engine, run["id"], location, reason)
                run["errors"].append(dict(location=location, reason=reason))
                counts["FAILED"] += 1
                continue
            first_seen.add(page["name"])
            seen.add(doc["vid"])
            if state in ("NEW", "UPDATED"):
                counts["inserted_passages"] += len(doc["parts"])
            counts[state] += 1
            counts["retired"] += retired
            counts["duplicate_passages"] += doc["duplicates"]
            for k, v in {
                **meta,
                **{k: doc[k] for k in ("set_id", "revision", "effective")},
            }.items():
                missing[k] += int(not v)
            for p in doc["parts"]:
                docs[doc["doc"]] += 1
                sections[p["section"]] += 1
                counts["repeated_texts"] += int(p["checksum"] in passage_hashes)
                passage_hashes.add(p["checksum"])
                lengths.append(p["last_word"] - p["first_word"])
    finally:
        http.close()
    counts["generated"] = len(lengths)
    run.update(
        status="FAILED" if counts["FAILED"] else "processed",
        counts=dict(counts),
        accepted=len(seen),
        accepted_names=sorted(first_seen),
        logical_documents=len(docs),
        by_document=dict(docs),
        sections=dict(sections),
        missing=dict(missing),
        normalized_ingredients=len(
            {i["rxcui"] for r in cache.values() for i in r["ingredients"]}
        ),
        normalization_counts=dict(Counter(r["status"] for r in cache.values())),
        lengths={
            f.__name__: f(lengths)
            for f in [min, max, statistics.mean, statistics.median]
        }
        if lengths
        else {},
        processing_seconds=time.monotonic() - start - db_time,
        db_seconds=db_time,
        fetched=sum(p["count"] for p in run["pages"]),
        finished=utc_now(),
    )
    register(engine, run)
    if counts["FAILED"]:
        raise RuntimeError("Rejected documents. Inspect run report.")
