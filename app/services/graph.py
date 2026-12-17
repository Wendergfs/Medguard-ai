"""Neo4j graph indexes topics and bibliographic references, not clinical relations."""

import json

from neo4j import GraphDatabase

from app.core.config import Settings
from app.core.util import utc_now


class GraphStore:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def enabled(self):
        return bool(self.settings.neo4j_uri) and self.settings.medguard_mode == "live"

    def driver(self):
        return GraphDatabase.driver(
            self.settings.neo4j_uri,
            auth=(
                self.settings.neo4j_user,
                self.settings.neo4j_password.get_secret_value(),
            ),
            connection_timeout=4,
            max_transaction_retry_time=3,
        )

    def ready(self):
        if not self.enabled:
            return "disabled"
        try:
            with self.driver() as driver:
                driver.verify_connectivity()
            return "connected"
        except Exception:
            return "unavailable"

    def index_and_retrieve(self, topic, ingredients, refs):
        if not self.enabled:
            return []
        at = utc_now()
        with self.driver() as driver:

            def query(statement, **params):
                return driver.execute_query(
                    statement, parameters_=params, database_="neo4j"
                )[0]

            query(
                "CREATE CONSTRAINT mg_topic IF NOT EXISTS "
                "FOR (t:ResearchTopic) REQUIRE t.id IS UNIQUE"
            )
            query(
                "CREATE CONSTRAINT mg_ingredient IF NOT EXISTS "
                "FOR (i:Ingredient) REQUIRE i.rxcui IS UNIQUE"
            )
            query(
                "CREATE CONSTRAINT mg_reference IF NOT EXISTS "
                "FOR (r:EvidenceReference) REQUIRE r.key IS UNIQUE"
            )
            query(
                """
                MERGE (t:ResearchTopic {id:$topic})
                WITH t UNWIND $ingredients AS item
                MERGE (i:Ingredient {rxcui:item.rxcui})
                SET i.name=item.name
                MERGE (t)-[:COVERS]->(i)
            """,
                topic=topic,
                ingredients=ingredients,
            )
            if refs:
                items = [
                    {"key": ref["key"], "payload": json.dumps(ref, ensure_ascii=False)}
                    for ref in refs
                ]
                query(
                    """
                    MATCH (t:ResearchTopic {id:$topic})
                    UNWIND $refs AS item
                    MERGE (r:EvidenceReference {key:item.key})
                    SET r.payload=item.payload
                    MERGE (t)-[rel:INDEXED_REFERENCE]->(r)
                    SET rel.indexed_at=$at
                """,
                    topic=topic,
                    refs=items,
                    at=at,
                )

            records = query(
                """
                MATCH (:ResearchTopic {id:$topic})-[rel:INDEXED_REFERENCE]
                      ->(r:EvidenceReference)
                RETURN r.payload AS payload, rel.indexed_at AS indexed_at
                ORDER BY rel.indexed_at DESC LIMIT 25
            """,
                topic=topic,
            )
            return [
                {**json.loads(row["payload"]), "indexed_at": row["indexed_at"]}
                for row in records
            ]
