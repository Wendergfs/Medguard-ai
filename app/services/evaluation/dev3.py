"""Frozen development comparison. Run from the repository root."""

import json
from pathlib import Path
from time import perf_counter

import numpy as np

from app.core.database import evidence_engine
from app.services.bge import MODEL, REV
from app.services.dense import manifest
from app.services.evaluation.metrics import Case, evaluate
from app.services.hybrid import Request, retrieve
from app.services.sync import sync
from app.services.vectors import NAME, client


def run(c):
    data = json.loads(Path("examples/dev3.json").read_text())
    digest, items = manifest(c)
    if data["snapshot"] != digest:
        raise ValueError("Development corpus drift")
    health = sync(c, client(), check=True)
    if health["pending"] or health["stale"]:
        raise RuntimeError("Index drift")
    config = Request(query="warmup").model_dump(exclude={"mode", "query", "medication"})
    meta = dict(
        snapshot=digest,
        model=MODEL,
        revision=REV,
        collection=NAME,
        config=config,
        dataset="dev3",
        active=items,
    )
    Path("examples/snapshot3.json").write_text(json.dumps(meta, indent=1) + "\n")
    for mode in ("postgres_fts", "qdrant_dense", "hybrid_rrf"):
        cases = []
        times = []
        retrieve(c, Request(query="warmup", mode=mode))
        details = []
        for row in data["questions"]:
            r = Request(query=row["query"], medication=row["medication"], mode=mode)
            start = perf_counter()
            response = retrieve(c, r)
            times.append(round(1000 * (perf_counter() - start), 2))
            if (
                response.degraded
                or response.snapshot != digest
                or response.resolution not in ("resolved", "unfiltered")
            ):
                raise RuntimeError("Invalid experiment")
            ids = [h.pid for h in response.hits]
            cases.append(Case(ids, row["relevant"], not ids, "passage"))
            details.append(
                dict(
                    ids=ids,
                    ms=times[-1],
                    ranks=[[h.lexical_rank, h.dense_rank] for h in response.hits],
                )
            )
        result = evaluate(cases, source=mode, depth=10)
        for key in ("positive_abstention_rate", "negative_abstention_rate"):
            result.pop(key)
        result.update(snapshot=digest, ms=np.percentile(times, [50, 95]).tolist())
        print(result, flush=True)
        Path(f"examples/dev3_{mode}.json").write_text(
            json.dumps(dict(result, details=details), indent=1) + "\n"
        )


if __name__ == "__main__":
    with (
        evidence_engine()
        .connect()
        .execution_options(isolation_level="REPEATABLE READ") as conn
    ):
        run(conn)
