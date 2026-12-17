"""Replay latest per-PID events against a consistent active snapshot."""

import json
import os
import time
from itertools import batched
from pathlib import Path

from qdrant_client import models as m
from sqlalchemy import text

from app.core.database import evidence_engine
from app.services.bge import MODEL, REV, encode
from app.services.retrieval import COLUMNS, Hit
from app.services.vectors import NAME, client, ensure, points

ACTIVE = (
    COLUMNS
    + """0 AS score
FROM corpus.passages p JOIN corpus.versions v USING(vid)
JOIN corpus.runs r USING(rid)
WHERE p.active AND v.active
"""
)


def records(c):
    events = {}
    for pid, seq, action in c.execute(
        text("select pid,seq,action from corpus.events order by seq")
    ):
        events[pid] = (seq, action)
    for row in c.execute(text(ACTIVE + " ORDER BY p.pid")).mappings():
        h = Hit.model_validate(dict(row, label_rxcuis=row["label_rxcuis"] or []))
        seq, action = events[h.pid]
        if action not in ("INDEX", "REINDEX"):
            raise ValueError("Inconsistent event log")
        yield h, seq


def inventory(q, name):
    offset = None
    out = {}
    while True:
        rows, offset = q.scroll(name, limit=200, offset=offset, with_vectors=True)
        for row in rows:
            p = row.payload
            if (
                not p
                or p.get("model") != MODEL
                or p.get("revision") != REV
                or len(row.vector) != 384
            ):
                raise ValueError("Foreign vector")
            out[str(row.id)] = p
        if offset is None:
            return out


def retry(operation, *args, **kwargs):
    for attempt in range(3):
        try:
            return operation(*args, **kwargs)
        except Exception as exc:
            print("sync failure", type(exc).__name__, attempt + 1, flush=True)
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def sync(c, q, name=NAME, batch=8, check=False):
    started = time.monotonic()
    if not c.scalar(text("select pg_try_advisory_xact_lock(301934)")):
        raise RuntimeError("Sync already running")
    if not check:
        retry(ensure, q, name)
    current = retry(inventory, q, name)
    expected = {}
    pending = []
    parents = set()
    for h, seq in records(c):
        if h.pid in parents:
            raise ValueError("Duplicate PID")
        parents.add(h.pid)
        for uid, p, s in points(h, seq):
            expected[uid] = p
            if current.get(uid) != p:
                pending.append((uid, p, s))
    stale = sorted(current.keys() - expected.keys())
    last = c.scalar(text("SELECT coalesce(max(seq),0) FROM corpus.events"))
    stats = dict(
        observed_seq=last,
        collection=name,
        parents=len(parents),
        vectors=len(expected),
        pending=len(pending),
        stale=len(stale),
    )
    if check:
        return stats
    if stale:
        # A wrong/empty DATABASE_URL must not purge another corpus.
        known = set(c.scalars(text("SELECT pid FROM corpus.events")))
        if any(current[uid]["pid"] not in known for uid in stale):
            raise ValueError("Orphans outside event history, verify database")
    print(stats, flush=True)
    for i, group in enumerate(batched(pending, batch)):
        vectors = encode([x[2] for x in group])
        items = [
            m.PointStruct(id=u, vector=v, payload=p)
            for (u, p, _), v in zip(group, vectors, strict=True)
        ]
        retry(q.upsert, name, items, wait=True)
        if i % 10 == 0:
            print(i * batch + len(group), time.monotonic() - started, flush=True)
    if stale:
        retry(q.delete, name, m.PointIdsList(points=stale), wait=True)
    if retry(inventory, q, name) != expected:
        raise RuntimeError("Reconciliation failed")
    return dict(stats, seconds=time.monotonic() - started, verified=True)


if __name__ == "__main__":
    with (
        evidence_engine()
        .connect()
        .execution_options(isolation_level="REPEATABLE READ") as conn
    ):
        result = sync(conn, client(), batch=int(os.getenv("MG_BATCH", "8")))
        # Diagnostic only. Per-window acknowledgements remain authoritative.
        path = Path(os.getenv("MG_PROGRESS", "data/" + NAME + ".json"))
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(result))
        tmp.replace(path)
        print(result)
