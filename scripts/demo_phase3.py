"""Authenticated in-process FastAPI demo with real local providers."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def run(folder):
    key = uuid4().hex
    settings = Settings(
        _env_file=None,
        medguard_mode="demo",
        medguard_api_key=key,
        medguard_db_path=Path(folder) / "demo.db",
        medguard_worker_enabled=False,
        neo4j_uri="",
    )
    with TestClient(create_app(settings)) as client:
        client.headers["X-API-Key"] = key
        prefix = "/api/v2/evidence/"

        def request(route, **payload):
            response = (
                client.post(prefix + route, json=payload)
                if payload
                else client.get(prefix + route)
            )
            response.raise_for_status()
            return response.json()

        status = request("index")
        print(status, flush=True)
        if not status["synchronized"]:
            raise RuntimeError("Synchronize first")
        for mode, query in [
            ("postgres_fts", "fluconazole hypersensitivity"),
            ("qdrant_dense", "elderly participants in studies of acyclovir cream"),
            ("hybrid_rrf", "fluconazole hypersensitivity excipients"),
        ]:
            r = request("search", query=query, mode=mode)
            if r["mode"] != mode or not r["hits"]:
                raise RuntimeError("Search failed")
            print(
                mode,
                [
                    (h["pid"][:10], h["lexical_rank"], h["dense_rank"])
                    for h in r["hits"]
                ],
            )
        print(request("search", query="interaction", medication="amoxicillin"))
        for query in (
            "Fluconazole hypersensitivity excipients?",
            "What is the orbital period of planet Zorblaxium?",
        ):
            print(json.dumps(request("answer", query=query)), flush=True)


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        run(folder)
