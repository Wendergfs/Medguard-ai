"""Integration check against an actual Neo4j instance; synthetic fixture only."""

import argparse
from uuid import UUID, uuid4

from app.core.config import Settings
from app.services.graph import GraphStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--phase", choices=["all", "seed", "verify", "cleanup"], default="all"
    )
    parser.add_argument("--token", type=UUID, default=None)
    args = parser.parse_args()
    if args.phase != "all" and args.token is None:
        parser.error("--token is required for separate phases")

    settings = Settings()
    if not settings.neo4j_uri or not settings.neo4j_password.get_secret_value():
        raise SystemExit(
            "Set NEO4J_URI and NEO4J_PASSWORD before this integration test."
        )

    graph = GraphStore(settings.model_copy(update={"medguard_mode": "live"}))
    token = str(args.token or uuid4())
    topic = "integration-topic:" + token
    ingredient = "integration-ingredient:" + token
    ref = "integration-reference:" + token

    def cleanup():
        with graph.driver() as driver:
            driver.execute_query(
                "MATCH (t:ResearchTopic {id:$id}) DETACH DELETE t",
                id=topic,
                database_="neo4j",
            )
            driver.execute_query(
                "MATCH (i:Ingredient {rxcui:$id}) DETACH DELETE i",
                id=ingredient,
                database_="neo4j",
            )
            driver.execute_query(
                "MATCH (r:EvidenceReference {key:$id}) DETACH DELETE r",
                id=ref,
                database_="neo4j",
            )

    def seed():
        # Two identical writes must produce one unique node and edge.
        for _ in range(2):
            records = graph.index_and_retrieve(
                topic,
                [{"rxcui": ingredient, "name": "Synthetic integration fixture"}],
                [{"key": ref, "title": "Synthetic connectivity check"}],
            )
            assert len([item for item in records if item["key"] == ref]) == 1

    def verify():
        assert graph.ready() == "connected"
        with graph.driver() as driver:
            rows, _, _ = driver.execute_query(
                """
                MATCH (t:ResearchTopic {id:$topic})
                    -[:COVERS]->(i:Ingredient {rxcui:$ingredient})
                MATCH (t)-[:INDEXED_REFERENCE]->(r:EvidenceReference {key:$ref})
                RETURN count(*) AS relationship_count
                """,
                topic=topic,
                ingredient=ingredient,
                ref=ref,
                database_="neo4j",
            )
            assert rows[0]["relationship_count"] == 1
            constraints, _, _ = driver.execute_query(
                "SHOW CONSTRAINTS YIELD name RETURN name", database_="neo4j"
            )
            assert {"mg_topic", "mg_ingredient", "mg_reference"} <= {
                row["name"] for row in constraints
            }
        # A retrieval with no fresh reference must still return the stored reference.
        historical = graph.index_and_retrieve(
            topic,
            [{"rxcui": ingredient, "name": "Synthetic integration fixture"}],
            [],
        )
        assert any(record["key"] == ref for record in historical)

    if args.phase == "cleanup":
        cleanup()
        print("PASS: synthetic graph fixture removed.")
        return
    try:
        if args.phase in {"all", "seed"}:
            seed()
        verify()
        print("PASS: Neo4j constraints, idempotent indexing and historical retrieval.")
        if args.phase == "seed":
            print("Fixture seeded for restart verification.")
    finally:
        if args.phase in {"all", "verify"}:
            cleanup()


if __name__ == "__main__":
    main()
