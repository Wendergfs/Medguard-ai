# MedGuard AI 4.0 — full-stack research workspace

## Phase 2 | Ingestion documentaire

[Commandes PowerShell et Docker](docs/DATA_INGESTION.md) · [Sources](docs/DATA_SOURCES.md) · [Schéma](docs/DATA_SCHEMA.md) · [Versioning](docs/DATA_VERSIONING.md) · [Résultats réels](docs/DATA_QUALITY_REPORT.md)

Le CLI `uv run --locked python -m app.ingestion --help` est indépendant du dashboard. Il conserve les pages openFDA et les passages PostgreSQL. L’application interactive ci-dessous reste en mode recherche bibliographique. Aucun index vectoriel ni système de prescription n’est fourni.

**Academic evidence-grounded medication research and reference discovery.** Single-server application with a dedicated responsive frontend, FastAPI backend, durable SQLite job queue, LangGraph orchestration, Neo4j indexing, bibliographic metadata review and exports.

> **Scope:** research prototype, not a medical device or clinical decision-support system. It retrieves source metadata and identifies research topics, not confirmed drug interactions. It does not recommend medication use, dosage, substitutions, or treatment. Do not enter patient information or use results to make medical decisions.

![MedGuard AI 4.0 synthetic dashboard](docs/frontend-dashboard.png)

## Start here — Windows, without Docker

This is the recommended path if Docker Desktop reports `exec format error` even for official Python images. You need Python 3.12 installed on Windows, an internet connection for the first dependency installation, and PowerShell. No Node.js, npm, database server or Neo4j is required for the synthetic demo.

1. Extract the ZIP and open the extracted `Medguard-AI` directory in VS Code.
2. Open a PowerShell terminal in that directory.
3. Execute:

```powershell
py -3.12 --version
powershell -NoProfile -File .\start.ps1
```

If PowerShell blocks the script, review its contents before launching it with process-local script policy:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1
```

The script creates a local virtual environment, installs the hash-locked dependencies, generates a private `.env` only if absent, and starts the server. It never needs virtual environment activation and never replaces an existing `.env`. Leave the terminal running. Open **http://127.0.0.1:8000/workspace** in your browser.

In a second terminal, retrieve the workspace key privately:

```powershell
Get-Content .env | Select-String "^MEDGUARD_API_KEY="
```

Copy only the value following `=` into the dashboard. Select **New research**, click **Use synthetic demo names**, acknowledge the research-only scope, and choose **Start research**. In the session explorer, inspect source coverage, evidence, graph, audit trail and exports. The key stays in browser memory and is cleared by disconnect/reload. Never share credentials or commit `.env`.

Stop the API with Ctrl+C. To use a different local port or skip dependency reinstallation after the first successful startup:

```powershell
powershell -NoProfile -File .\start.ps1 -Port 8001 -SkipInstall
```

### Manual local setup (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock.txt
if (!(Test-Path .env)) { .\.venv\Scripts\python.exe scripts/init_env.py }
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Linux/macOS (Python 3.12):

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements.lock.txt
test -f .env || .venv/bin/python scripts/init_env.py
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### Docker Compose (full infrastructure)

Requires Docker Desktop/Engine running and Python 3.12 for initialization. The Docker startup helper tests the official Python image before starting the stack. Version 4 uses an explicit system Python executable, a hash-locked install, a build-time Uvicorn check, and `python:3.12-slim-bookworm` by default rather than the earlier slim image.

Stop any locally running API on port 8000 first. In PowerShell:

```powershell
powershell -NoProfile -File .\start-docker.ps1
```

Manual Docker startup:

```powershell
docker run --rm python:3.12-slim-bookworm python --version
if (!(Test-Path .env)) { python scripts/init_env.py }
docker compose up --build -d --wait --wait-timeout 240
docker compose ps
```

If the base-image test itself fails, the Docker runtime/image problem must be resolved separately; use the local startup instead. V4 cannot guarantee repairs to a broken Docker engine. The configurable build argument `PYTHON_BASE_IMAGE` may select another compatible official Python 3.12 Linux image after its standalone test passes. See [deployment and troubleshooting](docs/DEPLOYMENT_V4.md).

| URL | Purpose |
| --- | --- |
| http://127.0.0.1:8000/workspace | Full research frontend |
| http://127.0.0.1:8000/docs | Interactive FastAPI / Swagger |
| http://127.0.0.1:8000/health | Process health |
| http://127.0.0.1:8000/ready | Readiness |
| http://127.0.0.1:7474 | Neo4j Browser (Docker only) |

Neo4j's user is `neo4j`; the password is generated in `.env`. Demo mode does not write synthetic records into the live Neo4j database, but the session-specific graph is available in the frontend.

To enable public-source metadata research, edit `MEDGUARD_MODE=live` in `.env` and restart the API. Live graph indexing requires a configured Neo4j instance; the Docker stack provides it. Live mode uses RxNorm, PubMed and openFDA; availability varies and missing or ambiguous metadata is not treated as a conclusion. Old sessions retain their original modes.

To stop Docker without deleting its volumes:

```powershell
docker compose down
```

Local and Docker data stores are separate. Do not use `docker compose down -v` unless you deliberately intend to delete the databases. Existing credentials and stored data are not bundled in the ZIP.

## Project structure

```text
Medguard-AI/
├── frontend/              # Dedicated HTML, CSS and JavaScript frontend
│   ├── index.html
│   └── assets/
│       ├── app.js
│       └── styles.css
├── app/
│   ├── main.py           # FastAPI and static frontend serving
│   ├── api/              # Authenticated research endpoints
│   ├── core/             # Configuration / utility functions
│   ├── models/           # Validated request shapes
│   ├── services/         # LangGraph, queue, graph, ranking and datawork
│   └── tools/            # Public metadata source adapters
├── scripts/              # Credentials, smoke tests, graph and Docker checks
├── tests/                # Backend unit and integration tests
├── docs/                 # Architecture, deployment and validation
├── start.ps1             # Docker-free Windows startup
├── start-docker.ps1      # Docker preflight and startup
├── requirements.lock.txt # Hash-pinned runtime dependencies (pip)
├── uv.lock               # Locked runtime and development dependencies
├── Dockerfile
└── compose.yaml
```

The frontend uses standards-based HTML, CSS and JavaScript and is served by FastAPI on the same origin. It has no separate build step, CDN dependency, mock-only API, or Node.js runtime requirement. Overview, query creation, paginated history, session explorer with five tabs, connection and readiness status, metadata filters, review and export all call actual API endpoints.

## Implemented functionality

- RxNorm normalized lookup; single related ingredient resolution when unambiguous. Multi-ingredient or ambiguous results require refinement, not automatic guesses.
- openFDA labeling metadata, optional locally extracted label index, and PubMed research-topic literature metadata.
- Pairwise **research topic** generation and searches. Pair connections are not confirmed clinical interactions.
- Five-stage LangGraph pipeline: normalize → retrieve → verify metadata → index/retrieve graph → report.
- Neo4j nodes for ingredients, research topics and references. Graph-indexed retrieval and deterministic grounded reports; no clinical LLM or clinical claim generation.
- Durable SQLite queue with leases, progress, cancellation of queued work, failure recovery, queue bounds, audit events, session history and source coverage.
- TF-IDF cosine metadata ranking with graph-topic context, canonical source URL validation, metadata and snapshot SHA-256 fingerprints, and persistent human reference selection.
- Interactive responsive dashboard, graph node focus, research history, search, JSON and CSV exports (formula injection guard).
- API-key authentication, local network binding, non-root container, parameterized SQL/Cypher, output encoding, and no committed secrets.
- Streaming SPL audits and extractors, synthetic fixture, automated tests, Docker configuration and GitHub Actions.

## API

Root, health, docs and OpenAPI remain public local system endpoints. Research routes require the `X-API-Key` header; Swagger's Authorize control supports the same key.

| Method | Route | Function |
| --- | --- | --- |
| GET | /api/v2/status | Mode, graph availability and job counts |
| POST | /api/v2/sessions | Queue research (202) |
| GET | /api/v2/sessions | History with limit and offset |
| GET | /api/v2/sessions/{id} | Status, progress, report, review and audit |
| POST | /api/v2/sessions/{id}/search | Ranked metadata search |
| GET | /api/v2/sessions/{id}/graph | Graph projection |
| PUT | /api/v2/sessions/{id}/review | Include/exclude/unreview reference |
| POST | /api/v2/sessions/{id}/cancel | Cancel queued job |
| GET | /api/v2/sessions/{id}/export/json | Full research snapshot and review |
| GET | /api/v2/sessions/{id}/export/csv | Evidence inventory |
| DELETE | /api/v2/sessions/{id} | Delete inactive session and reviews |

Example **synthetic demo only** body:

```json
{"names":["Research Alpha","Research Beta"],"research_only":true}
```

Source adapters return references and coverage information, not medical guidance. Review selections are bibliographic decisions, not clinical adjudication.

## Original datawork utilities — rebuilt and expanded

The recovered repository ZIP contained the original API and placeholder packages, but no newer datawork scripts. This delivery recreates their named entry points from the provided project specification. Each utility shares a streaming implementation using `ijson`, deduplicates source record IDs with temporary SQLite state, and tracks identity and section coverage. For reproducible research, the extractors emit metadata, text lengths, section flags and passage hashes instead of exporting raw clinical passages. The bundled CSV and JSON example are explicitly synthetic replacements, not the original sample.

Input exports: openFDA SPL JSON files with a top-level `results` array, generally named `drug-label-*.json`. Keep large source dumps outside Git.

```powershell
# Demonstrate with the included synthetic fixture
uv run python app/services/datawork/audit_labels.py --input-dir examples
uv run python app/services/datawork/extract_evidence.py --input-dir examples --output data/drug_label_evidence.jsonl
uv run python app/services/datawork/extract_interaction_candidates.py --input-dir examples --output data/interaction_candidates.jsonl
uv run python app/services/datawork/audit_interaction_candidates.py --input data/interaction_candidates.jsonl --output data/interaction_audit_report.json
```

| Script | Output |
| --- | --- |
| audit_labels.py | Section availability and record counts |
| audit_interactions.py | ID missingness, duplicates, section counts |
| audit_evidence_quality.py | Identity coverage and interaction text lengths |
| check_interaction_text.py | Metadata audit and missing-identity sample |
| inspect_missing_identity.py | Unidentified record IDs, counts, fingerprints |
| extract_evidence.py | Deduplicated label reference metadata JSONL |
| extract_interaction_candidates.py | Unreviewed interaction-section metadata JSONL |
| audit_interaction_candidates.py | JSON summary of extracted candidates |
| inspect_unidentified_candidates.py | Limited metadata sample from candidate file |

All source-directory commands support `--input-dir`, `--glob`, `--output` and inspection limit `--limit`. Candidate-file commands use `--input`. By default all relative outputs are in the working directory. To incorporate an extraction from a **real** SPL dataset in live mode, configure `MEDGUARD_LABEL_INDEX=data/drug_label_evidence.jsonl` for direct local execution or `MEDGUARD_LABEL_INDEX=/datawork/drug_label_evidence.jsonl` for Docker's read-only data mount, and restart the API. Only matching RxCUIs and valid label set IDs are returned.

## Isolated Docker integration validation

Start Docker Desktop or Docker Engine, then execute this one command from the project directory:

```powershell
python scripts/validate_docker.py
```

The runner creates a uniquely named temporary Compose project with generated test credentials, no published host ports, and separate named volumes. It builds the image, waits for service health, tests the demo API and real Neo4j integration, restarts both services with the volumes retained, verifies persistent graph and review records, and removes only its own test containers and volumes. It does not reuse or delete your normal deployment data. Internet access may be required to pull images and install dependencies.

The same gate is configured in GitHub Actions. The official Compose CLI configuration check and equivalent native/runtime dependency checks passed here; the actual Docker daemon build/start is still to be run on a Docker-enabled machine. See [Deployment validation](docs/DEPLOYMENT_VALIDATION.md).

## Tests

```powershell
uv sync --locked --extra dev
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
```

With a running demo-mode server and generated `.env`:

```powershell
uv run --locked python scripts/smoke_test.py
```

For the optional browser test (install Playwright separately; it is not needed to run the application):

```powershell
uv run --locked --with playwright==1.62.0 playwright install chromium
uv run --locked --with playwright==1.62.0 python scripts/browser_test.py
```

The test launches an isolated temporary API and SQLite store with a generated key. It performs UI authentication, synthetic job creation, evidence ranking, persistent review, filters, graph exploration, downloads, history and mobile-layout checks. Pass `--screenshots docs` to capture screenshots. It does not use or overwrite local research data. See [V4 validation](docs/VALIDATION_V4.md).

Tests include actual LangGraph execution, persistent worker/queue/API integration, provider response fixtures, metadata validation, source failure, graph integration adapter, TF-IDF, reference review, CSV export and SPL streaming. A mocked provider response is not a live-service test. See `docs/VALIDATION.md` for the actual test evidence, including the native Neo4j integration and restart checks.

## Limitations and production-readiness boundary

This is a local, single-workspace academic research prototype. It is not a validated interaction database and should not be deployed for patient care. The public sources can change, source metadata can be incomplete, and a source-match is not confirmation of a clinical claim. Graph relationships record topic indexing, not physiological mechanisms or severity. Metadata SHA-256 fingerprints are not authentication or digital signatures. TF-IDF scores represent title/topic relevance, not evidence strength.

The fallback graph projection is generated from stored reference data when Neo4j is unavailable. Neo4j 5.26.32 Community was exercised in a native-server integration test, including live indexing, historical retrieval and restart persistence. The graph service is required for readiness whenever configured in live mode. Queue recovery marks expired running jobs failed; it does not automatically retry potentially duplicated requests. Session deletion removes local SQLite reports/reviews/audit records but does not erase the shared public Neo4j index. Live sources receive submitted public terminology; do not enter personal information.

Before a broader deployment, implement organizational authentication, tenancy isolation, authorization policies, encrypted transport and secrets management, rate limits, retention governance, monitoring, dependency and infrastructure scanning, and independent domain review.

See [Architecture](docs/ARCHITECTURE.md) for workflow, graph design and tradeoffs.

### Optional Neo4j integration check (run after Docker startup)

```powershell
docker compose exec api python -m scripts.check_neo4j
```

This opt-in check uses isolated synthetic graph nodes and removes them after the check. It requires the Docker graph service to be healthy. If running it outside Docker, configure `NEO4J_URI` and `NEO4J_PASSWORD` in your environment and invoke `uv run --locked python -m scripts.check_neo4j`.
