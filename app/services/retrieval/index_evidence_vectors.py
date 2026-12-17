from __future__ import annotations

import argparse
import os
from itertools import islice
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import engine
from app.models import EvidencePassage, MedicationMention
from app.services.retrieval.qdrant_store import (
    DEFAULT_COLLECTION,
    DEFAULT_EMBEDDING_MODEL,
)

COLLECTION_NAME = os.getenv("QDRANT_COLLECTION", DEFAULT_COLLECTION)
EMBEDDING_MODEL = os.getenv(
    "QDRANT_EMBEDDING_MODEL",
    DEFAULT_EMBEDDING_MODEL,
)
CHUNK_WORDS = 220
CHUNK_OVERLAP_WORDS = 40
UPLOAD_BATCH_SIZE = 64


def chunk_text(text: str) -> list[str]:
    words = text.split()
    if not words:
        return []
    step = CHUNK_WORDS - CHUNK_OVERLAP_WORDS
    return [
        " ".join(words[start : start + CHUNK_WORDS])
        for start in range(0, len(words), step)
    ]


def create_collection(client, recreate: bool) -> None:
    from qdrant_client import models

    exists = client.collection_exists(collection_name=COLLECTION_NAME)
    if exists and recreate:
        client.delete_collection(collection_name=COLLECTION_NAME)
        exists = False
    if exists:
        raise RuntimeError(
            f"Collection {COLLECTION_NAME!r} already exists. Use --recreate "
            "to rebuild this MedGuard evidence index and remove stale chunks."
        )

    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=models.VectorParams(
            size=client.get_embedding_size(EMBEDDING_MODEL),
            distance=models.Distance.COSINE,
        ),
    )
    client.create_payload_index(
        collection_name=COLLECTION_NAME,
        field_name="matched_rxcuis",
        field_schema=models.PayloadSchemaType.KEYWORD,
        wait=True,
    )


def iter_batches(iterable, size: int):
    iterator = iter(iterable)
    while batch := list(islice(iterator, size)):
        yield batch


def index_evidence(recreate: bool = False) -> None:
    from qdrant_client import QdrantClient, models

    qdrant_url = os.getenv("QDRANT_URL")
    if not qdrant_url:
        raise RuntimeError(
            "QDRANT_URL is not configured. Set it in .env or the environment."
        )

    client = QdrantClient(
        url=qdrant_url,
        api_key=os.getenv("QDRANT_API_KEY") or None,
        timeout=30,
    )
    create_collection(client, recreate=recreate)

    statement = (
        select(
            EvidencePassage.id,
            EvidencePassage.source_record_id,
            EvidencePassage.effective_time,
            EvidencePassage.version,
            EvidencePassage.source_text,
            EvidencePassage.extraction_status,
            func.array_agg(func.distinct(MedicationMention.rxcui))
            .filter(MedicationMention.rxcui.is_not(None))
            .label("matched_rxcuis"),
        )
        .outerjoin(
            MedicationMention,
            MedicationMention.passage_id == EvidencePassage.id,
        )
        .group_by(EvidencePassage.id)
        .order_by(EvidencePassage.id)
    )

    passages_processed = 0
    chunks_uploaded = 0
    with Session(engine) as session:
        result = session.execute(statement).yield_per(UPLOAD_BATCH_SIZE)
        point_batch = []

        for row in result:
            passage_id = int(row.id)
            rxcuis = sorted({str(rxcui) for rxcui in (row.matched_rxcuis or [])})
            for chunk_index, chunk in enumerate(chunk_text(row.source_text)):
                point_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        f"medguard-evidence:{passage_id}:{chunk_index}",
                    )
                )
                point_batch.append(
                    models.PointStruct(
                        id=point_id,
                        vector=models.Document(
                            text=chunk,
                            model=EMBEDDING_MODEL,
                        ),
                        payload={
                            "evidence_passage_id": passage_id,
                            "source_record_id": row.source_record_id,
                            "effective_time": row.effective_time,
                            "version": row.version,
                            "extraction_status": row.extraction_status,
                            "matched_rxcuis": rxcuis,
                            "chunk_index": chunk_index,
                        },
                    )
                )
                if len(point_batch) >= UPLOAD_BATCH_SIZE:
                    client.upload_points(
                        collection_name=COLLECTION_NAME,
                        points=point_batch,
                        parallel=1,
                        wait=True,
                    )
                    chunks_uploaded += len(point_batch)
                    point_batch = []

            passages_processed += 1
            if passages_processed % 1000 == 0:
                print(f"Passages indexed: {passages_processed:,}")

        if point_batch:
            client.upload_points(
                collection_name=COLLECTION_NAME,
                points=point_batch,
                parallel=1,
                wait=True,
            )
            chunks_uploaded += len(point_batch)

    print("Evidence vector indexing finished.")
    print(f"  Collection: {COLLECTION_NAME}")
    print(f"  Embedding model: {EMBEDDING_MODEL}")
    print(f"  Passages processed: {passages_processed:,}")
    print(f"  Chunks uploaded: {chunks_uploaded:,}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Index imported FDA evidence passages into Qdrant."
    )
    parser.add_argument(
        "--recreate",
        action="store_true",
        help="Delete and rebuild only the configured MedGuard collection.",
    )
    index_evidence(recreate=parser.parse_args().recreate)
