# Architecture and design

## Components

```mermaid
flowchart TD
    A["Dashboard or secured API client"] --> B["FastAPI API v2"]
    B --> C[("SQLite job queue and audits")]
    C --> D["Background worker"]
    D --> E["LangGraph orchestration"]
    E --> F["RxNorm normalized lookup"]
    E --> G["PubMed + openFDA metadata"]
    G --> K["Metadata verification"]
    F --> K
    K --> H[("Neo4j reference graph")]
    H --> I["Graph-grounded deterministic report"]
    K --> I
    I --> C
    C --> J["TF-IDF ranking, reference review, JSON/CSV"]
    J --> A
```

## Model and graph semantics

- `Ingredient` with uniquely constrained `rxcui`.
- `ResearchTopic` with uniquely constrained `id`.
- `EvidenceReference` with uniquely constrained `key`.
- `ResearchTopic -[:COVERS]-> Ingredient` records indexing scope.
- `ResearchTopic -[:INDEXED_REFERENCE]-> EvidenceReference` records a source reference and indexing timestamp.
- The API graph projection also uses `RETURNED_REFERENCE` for current results.

No `INTERACTS_WITH` edge is asserted because a matched reference does not establish a clinical interaction. The Neo4j adapter is used in live mode when configured. Demo mode produces an explicitly synthetic session projection without storing fictional data in the shared graph.

## Durable workflow

Files are organized into API routes, core configuration/utilities, models, public source tools, services and datawork utilities. There is one polling background worker per API process. SQLite WAL and atomic transactions ensure bounded queue insertion and lease-based claims. A worker updates progress after each LangGraph stage and writes a final snapshot only while owning the lease. A job that remains running without a heartbeat for 30 minutes is marked failed on the next claim cycle. Queued work survives a restart. No stale job is blindly retried.

## Evidence integrity

Provider metadata is reduced to structured bibliographic records. A verifier checks source-specific record identifiers, canonical URL shape, title presence, and synthetic/live provenance. It does not verify the full paper or label's clinical meaning. The metadata and snapshot have SHA-256 fingerprints for comparison, not signatures. Current and previously indexed references are differentiated.

Ranking uses TF-IDF cosine similarity across titles, source, journal, and topic context, and returns a lexical relevance score only. Reports are deterministic; no LLM synthesizes medical or treatment claims. Interaction-section audits provide counts, identity presence and fingerprints for independent research review.

## Data handling

API inputs are bounded public names, with no free-form patient fields. Queue inputs are removed when jobs terminate; final normalized terminology remains in the session snapshot. The application stores no API keys in the SQLite database and includes no patient records. It uses a single installation-level API key. Both Docker ports are exposed on loopback. Review state is for selecting bibliographic references. Local session deletion cascades to associated reviews and audit events, not the shared Neo4j reference index.
