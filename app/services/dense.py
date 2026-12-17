"""Only PostgreSQL can authorize a candidate as evidence."""

import hashlib
import json
from functools import lru_cache

from qdrant_client import models as m
from sqlalchemy import text

from app.services.bge import MODEL, PREFIX, REV, encode
from app.services.retrieval import Hit
from app.services.sync import ALL
from app.services.vectors import NAME, client, points


def manifest(c):
    rows = c.execute(
        text("""
 SELECT p.pid,v.doc,v.vid,p.checksum,p.section,v.url,
 ARRAY(SELECT DISTINCT rxcui FROM corpus.mentions m
 WHERE m.vid=v.vid AND status='resolved' ORDER BY rxcui) AS ingredients,
 v.meta->'rxcui' AS labels
 FROM corpus.passages p JOIN corpus.versions v USING(vid)
 WHERE p.active AND v.active ORDER BY p.pid COLLATE "C"
 """)
    )
    items = [dict(row) for row in rows.mappings()]
    digest = hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()
    return digest, items


@lru_cache
def store():
    return client()


def dense(c, query, rx, section, depth, q=None, name=NAME):
    q = q or store()
    conditions = [
        m.FieldCondition(key=k, match=m.MatchValue(value=v))
        for k, v in [
            ("section", section),
            ("ingredient_rxcuis", rx),
            ("active", True),
            ("model", MODEL),
            ("revision", REV),
        ]
        if v is not None
    ]
    vector = encode([PREFIX + query])[0]
    hits = {}
    limit = 2 * depth
    while True:
        raw = q.query_points(
            name,
            query=vector,
            query_filter=m.Filter(must=conditions),
            limit=limit,
            search_params=m.SearchParams(exact=True),
        ).points
        ids = list({(r.payload or {}).get("pid") for r in raw})
        if not ids:
            return []
        rows = c.execute(
            text(ALL.replace("ORDER BY p.pid", "AND p.pid=ANY(:ids)")),
            {"query": "", "ids": ids},
        )
        latest = dict(
            c.execute(
                text("""SELECT pid,max(seq) FROM corpus.events
     WHERE pid=ANY(:ids) GROUP BY pid"""),
                {"ids": ids},
            ).all()
        )
        valid = {}
        for row in rows.mappings():
            h = Hit.model_validate(dict(row, label_rxcuis=row["label_rxcuis"] or []))
            if (rx and rx not in h.ingredient_rxcuis) or (
                section is not None and h.section != section
            ):
                continue
            if h.pid in latest:
                for uid, p, _ in points(h, latest[h.pid]):
                    valid[uid] = (h, p)
        for r in sorted(raw, key=lambda r: (-r.score, str(r.id))):
            if str(r.id) not in valid:
                continue
            h, p = valid[str(r.id)]
            if p != r.payload:
                continue
            hits.setdefault(
                h.pid,
                h.model_copy(
                    update=dict(
                        method="qdrant_dense", score=r.score, similarity=r.score
                    )
                ),
            )
        if len(hits) >= depth or len(raw) < limit:
            break
        limit *= 2
    ordered = sorted(hits.values(), key=lambda h: (-h.score, h.pid))[:depth]
    return [h.model_copy(update=dict(dense_rank=i)) for i, h in enumerate(ordered, 1)]
