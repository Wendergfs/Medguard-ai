# Validation report — V3.1 (17 December 2026)

This report documents checks actually performed. Synthetic fixtures are marked as such and are not clinical evidence or conclusions.

| Check | Result |
| --- | --- |
| Python 3.12 locked development environment | Passed |
| Automated unit/API/integration suite | 31 passed |
| Ruff lint and formatting | Passed |
| Python and JavaScript syntax checks | Passed |
| Running synthetic HTTP API | Passed |
| Runtime-only installation using Dockerfile dependency steps | Passed; no developer dependencies |
| Runtime-only API restart persistence | Passed; same completed session and review |
| Prior browser workflow (V3.0, carried into V3.1) | Connection, demo job, graph focus, search, review, JSON download and mobile layout passed |
| SPL synthetic audit and extractors | 3 records, 1 duplicate, 1 missing identity; 2 deduplicated metadata records |
| Live RxNorm normalization | Passed for two public research terms |
| Live openFDA retrieval | 6 source metadata references |
| Live PubMed retrieval | 10 source metadata references |
| Native Neo4j 5.26.32 Community configuration | Official distribution checksum and configuration validation passed |
| Live Neo4j index and retrieval | Passed: connection, uniqueness constraints, idempotent indexing, historical retrieval |
| Full live HTTP API with real Neo4j and public sources | Passed: 16 unique references, 16 indexed topic-reference edges; no source errors |
| Both native services stopped and restarted | Passed: same persisted SQLite report, review decision, Neo4j relationships and historical references |
| Official Docker Compose CLI | v5.6.0: deployment and isolated integration configurations passed |
| Pinned graph image registry tag | neo4j:5.26.32-community exists |
| Docker validation runner orchestration | Covered by test fixture; engine execution not performed here |
| Actual Docker image build, container startup and volume restart | Pending execution on Docker-capable host |

## Scope of verification

The public source result count above refers to captured bibliographic metadata, not confirmed drug interactions. No clinical conclusion was generated. The graph relationships indicate indexed research references, not clinical mechanism or safety. Native Neo4j was an actual local database, not a mock. The isolated Docker runner uses clearly synthetic demo inputs and a synthetic database fixture; it is configured in CI for a real Docker-enabled environment.

A Docker daemon and Docker CLI were unavailable and standard rootless UID mapping helpers were missing here. The runtime dependency install, real native service restart and official Compose model validation are useful checks but not the same as a container build or Compose execution. See `DEPLOYMENT_VALIDATION.md` and run `python scripts/validate_docker.py` with Docker running.

The original newer datawork scripts were absent from the recovered ZIP. Their named entry points were reconstructed from the project specification, with synthetic fixtures and metadata-only outputs. No large clinical source export is bundled.

Prior tested V3.0 dashboard screenshots: [dashboard](dashboard-demo.png) and [graph](graph-demo.png). Counts are synthetic test sessions, not medical outcomes. No generated credentials, datasets, or test databases are included in the release archive.
