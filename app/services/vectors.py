"""Rayen 399bca9 cosine store and UUID5 adapted to canonical windows."""

import os
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient
from qdrant_client import models as m

from app.services.bge import MODEL, REV, windows

NAME = f"mg_v2_bge_small_en_v15_{REV}_384_cos_510_48_fe074"


def client():
    return QdrantClient(
        url=os.getenv("MG_QDRANT_URL", "http://127.0.0.1:6335"), timeout=20
    )


def ensure(q, name=NAME):
    if not q.collection_exists(name):
        q.create_collection(
            name, vectors_config=m.VectorParams(size=384, distance=m.Distance.COSINE)
        )
    v = q.get_collection(name).config.params.vectors
    if v.size != 384 or v.distance != m.Distance.COSINE:
        raise ValueError("Incompatible collection")
    for key in ("section", "ingredient_rxcuis"):
        if key not in q.get_collection(name).payload_schema:
            q.create_payload_index(name, key, m.PayloadSchemaType.KEYWORD, wait=True)


def points(hit, event):
    for start, end, n, part in windows(hit.body):
        digest = sha256(part.encode()).hexdigest()
        uid = str(uuid5(NAMESPACE_URL, f"{NAME}/{hit.pid}/{start}/{end}/{digest}"))
        payload = hit.model_dump(
            mode="json",
            include={
                "pid",
                "doc",
                "vid",
                "url",
                "section",
                "ingredient_rxcuis",
                "label_rxcuis",
                "checksum",
                "active",
                "corpus_version",
            },
        )
        payload.update(
            model=MODEL,
            revision=REV,
            window=uid,
            start=start,
            end=end,
            tokens=n,
            window_hash=digest,
            event=event,
        )
        yield uid, payload, part
