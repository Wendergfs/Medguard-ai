# MedGuard AI — implementation and file guide

This document describes the project as it exists in the current working tree. It records completed work, how the modules fit together, and the responsibility of each source, configuration, migration, and evaluation file. Local raw datasets, generated files, secrets, virtual environments, and caches are not enumerated one by one; their locations and roles are described below.

> **Note:** This is a historical implementation log. Some "Not implemented" statements below predate the current RAG generation, agent tool calling / MCP endpoint, unified benchmark suite, and web workspace. For the current feature set, use [README.md](README.md), [docs/FEATURES.md](docs/FEATURES.md), and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) as the source of truth.

## 1. Project goal and current scope

MedGuard AI is intended to become an evidence-grounded medication safety system. A user should eventually be able to submit medications and relevant patient context, and receive a cautious explanation of potential medication risks with traceable sources. The repository has made progress on the evidence and workflow foundation, but it is not yet a clinically validated decision-support system.

### Implemented

- A FastAPI application with service health routes, evidence search, and an analysis workflow route.
- An offline data pipeline that reads local openFDA Structured Product Label (SPL) exports, extracts interaction-section passages, and records available product metadata.
- An RxNorm flat-file loader and a medication-name matching pipeline that attaches RxCUIs to candidate passages while preserving unresolved terms instead of guessing.
- A PostgreSQL schema, batch importer, schema migrations, exact RxNorm-term resolution, and evidence retrieval.
- PostgreSQL full-text search and an implemented Qdrant vector-index/search path. The retrieval service falls back to PostgreSQL when Qdrant is missing or unavailable.
- A rule-based evidence coverage verifier and a bounded LangGraph workflow that retrieves, routes, retries once in a limited case, and reports or abstains.
- Small retrieval and workflow evaluation scripts with fixed example cases.

### Not implemented or not established

- No Neo4j knowledge graph or GraphRAG path exists yet.
- There is no LLM reasoning, LLM-selected tool use, or openFDA/RxNorm live API integration. The current RxNorm loader reads `RXNCONSO.RRF`; FDA processing reads local JSON exports.
- The request schema does not accept age, pregnancy, kidney function, dose, route, or other patient context.
- The verifier uses lexical coverage and language patterns. It does not establish clinical truth, evaluate all interaction mechanisms, reconcile authoritative guidance, or replace pharmacist/clinician review.
- The available evidence scope is currently extracted drug-interaction label text, not all label sections or all clinical sources.
- Qdrant indexing/search code is present, but the most recent user-reported run found `QDRANT_URL` unset. Qdrant indexing and `--require-vector` evaluation have not yet been confirmed successful in the user's environment.
- The dependency declaration was changed to add Qdrant, but `uv.lock` still needs regeneration before a Docker build using `uv sync --locked` can be relied on.

## 2. Work completed and recorded results

The project progressed from exploratory scripts to a working retrieval/workflow foundation:

1. FDA label exports were audited, and interaction-section passages were extracted into candidate JSONL data.
2. RxNorm terms were loaded and matched against candidate text. The sample review process was run, and the user reported that the reviewed samples looked good. That is useful spot-check feedback, not full-dataset validation.
3. The candidate, terminology, and mention data were imported into PostgreSQL. A reported database snapshot contained 82,773 medications, 197,231 medication terms, 68,688 evidence passages, and 930,485 medication mentions. A separate integrity query reported 67,144 passages with mentions, 1,544 without mentions, and zero orphaned mentions.
4. The retrieval evaluator was reported passing 5/5 cases with lexical retrieval, including 3/3 positive source-hit cases. It checks example source IDs, RxNorm resolution, verifier statuses, and abstention/reporting behavior.
5. The LangGraph workflow evaluator was reported passing 3/3 cases: pair evidence routed to a human-review candidate, a no-hit query broadened once, and an unresolved medication caused abstention.
6. Qdrant support was added after those PostgreSQL-only evaluation results. The latest vector-required evaluation output in the work log showed `vector_status=not_configured`; it is not evidence that vector retrieval is operational yet.

The numbers above are snapshots from different pipeline runs. For example, a later matcher run reported 931,221 medication mentions before the database snapshot reported 930,485 imported mentions. Reconcile the source-file version and importer settings before treating these as exact current parity counts.

## 3. System flow

```mermaid
flowchart TD
    FDA[Local openFDA SPL JSON exports] --> EXTRACT[Extract interaction candidates]
    RX[Local RxNorm RXNCONSO.RRF] --> LOAD[Load RxNorm dictionary]
    EXTRACT --> MATCH[Match terms and retain unresolved names]
    LOAD --> MATCH
    MATCH --> REVIEW[Generate manual review samples]
    MATCH --> IMPORT[Batch import to PostgreSQL]
    EXTRACT --> IMPORT
    LOAD --> IMPORT
    IMPORT --> DB[(PostgreSQL: terms, medications, passages, mentions)]
    REQ[Evidence search request] --> API[FastAPI]
    API --> RESOLVE[Exact RxNorm term resolution]
    RESOLVE --> RET[Medication-filtered retrieval]
    RET --> FTS[PostgreSQL full-text search]
    RET --> QDRANT[Qdrant vector search when configured/indexed]
    FTS --> FUSE[Reciprocal rank fusion]
    QDRANT --> FUSE
    DB --> RESOLVE
    DB --> FTS
    DB --> FUSE
    FUSE --> VERIFY[Rule-based evidence coverage verifier]
    VERIFY --> OUT[Evidence, citations, diagnostics, review status]
    OUT --> GRAPH[Optional LangGraph bounded routing/retry/abstention]
```

The vector index is derived from PostgreSQL evidence and medication mentions. Qdrant returns passage IDs; PostgreSQL rechecks those IDs against the current medication filters and supplies the authoritative text and metadata. This keeps the returned evidence tied to database records rather than trusting vector payload text.

## 4. Runtime behavior and API

`app/main.py` mounts the routers from `app/api/evidence.py` and `app/api/analysis.py`, plus the root and liveness-style health endpoints.

| Route | Behavior |
| --- | --- |
| `GET /` | Returns service name, version, and running status. |
| `GET /health` | Returns a basic process response; it does not prove PostgreSQL or Qdrant is healthy. |
| `POST /evidence/search` | Resolves exact case-insensitive RxNorm terms, retrieves matching label passages, verifies coverage, and returns citations and retrieval diagnostics. |
| `POST /analysis/run` | Runs the deterministic LangGraph retrieval/verification/report-or-abstain flow. |
| `GET /docs` | FastAPI-generated interactive API docs. |
| `GET /openapi.json` | FastAPI-generated schema. |

Evidence search accepts `medications`, optional free-text `query`, `limit`, and `match_all_medications`. Medication inputs must be nonempty strings; request limits are enforced by the Pydantic request model. `match_all_medications=true` requires a passage to be linked to each resolved input medication. Resolution is exact against imported RxNorm term names; it is not fuzzy normalization.

For a query, PostgreSQL full-text results and Qdrant semantic results are combined using reciprocal rank fusion (RRF). If Qdrant is unset, missing its collection, or unavailable, the endpoint reports diagnostics and uses PostgreSQL retrieval. Results include resolved/unresolved inputs, matched RxCUIs, source label IDs and dates, excerpts, citation links, ranks, verifier results, and retrieval metadata. Without a query, retrieval uses the medication filter and recency ordering.

The analysis workflow has a bounded retry: if a query produces no evidence, it retries once without the free-text query while retaining medication and match-all constraints. It routes unresolved medication input to abstention. Evidence that passes the current lexical coverage checks is still labeled as a human-review candidate; the workflow does not produce a patient-specific clinical conclusion.

## 5. Data pipeline and database

### Offline pipeline order

Typical pipeline order from the project root:

```powershell
python app/services/datawork/extract_interaction_candidates.py
python -m app.services.terminology.rxnorm_loader
python -m app.services.terminology.medication_matcher
python -m app.services.terminology.create_matching_review_sample
python -m app.tools.create_tables
# Apply the SQL migrations to the target database, then:
python -m app.services.datawork.import_to_postgres
```

The extractor can find `drug-label-*.json` under `app/services/datawork/`, `data/raw/openfda/`, or the project root. RxNorm inputs are expected under `data/raw/rxnorm/`. Outputs under `data/` and generated datawork files are local artifacts and are generally excluded from source control.

The broad extractor `extract_evidence.py` is separate from the interaction-candidate route used by the medication matcher and current database import. Do not assume its output is imported by `import_to_postgres.py`.

### PostgreSQL data model

- `medications`: one canonical row per RxCUI and its preferred name.
- `medication_terms`: alternate RxNorm names with vocabulary/source, term type, term status, and preferred-term information.
- `evidence_passages`: extracted FDA source passage, record ID, effective date, version, extraction/review status, and source metadata.
- `medication_mentions`: link from a passage to a medication/RxCUI, including matched text, offsets, term type, and match status.

The importer uses batches and conflict-safe inserts. It can refresh derived mentions separately with `--refresh-mentions`; check row counts before retrying a partial import because earlier committed batches may remain.

`create_tables.py` creates missing tables but is not a migration tool. The migrations must be applied to the same PostgreSQL database used by the application. Migration `001` widens evidence record/version columns to `TEXT`; migration `002` adds indexes for normalized medication-term lookup and PostgreSQL full-text search.

## 6. Retrieval, vector indexing, and evaluation

The Qdrant path uses `qdrant-client[fastembed]` with `BAAI/bge-small-en-v1.5`. The indexing script splits each passage into overlapping 220-word chunks with 40-word overlap, embeds chunks locally, and records evidence ID, source/version metadata, and matched RxCUIs in each point payload. Medication IDs are indexed as keyword payloads for filtering. The vector collection is derived data and can be recreated from PostgreSQL.

Local development expects `QDRANT_URL=http://localhost:6333`; Compose uses `http://qdrant:6333` from inside the API container. The first embedding operation downloads the model. A first index or a full rebuild can take time for tens of thousands of passages. Rebuild with `python -m app.services.retrieval.index_evidence_vectors --recreate`; that deletes and recreates the configured collection.

The retrieval evaluator calls the running API rather than invoking the service directly. Run it from the repository root after starting the API and importing the expected database data:

```powershell
python -m app.services.retrieval.evaluate_evidence_retrieval
python -m app.services.retrieval.evaluate_evidence_retrieval --require-vector
```

The second command requires query cases to return usable vector candidates and hybrid mode; it should fail if Qdrant is not configured/indexed. The workflow evaluator calls `/analysis/run`:

```powershell
python -m app.services.agentic.evaluate_evidence_workflow
```

Both sets are small deterministic smoke/evaluation cases. They do not measure clinical safety or establish broad retrieval quality. The retrieval fixture has three positive expected-source cases, one unresolved-medication case, and one no-source case. The workflow fixture has three routing cases.

## 7. Folder-by-folder map

This map explains the purpose of each project directory. The following section lists every source/configuration/evaluation file and its individual role.

| Folder | Role and contents |
| --- | --- |
| `.` (repository root) | Project documentation, Python/package configuration, dependency lock, environment template, and Docker build/run configuration. |
| `app/` | Application source package. |
| `app/api/` | FastAPI route definitions and request validation for evidence search and the analysis workflow. |
| `app/core/` | Shared runtime infrastructure, currently PostgreSQL connection/session setup. |
| `app/models/` | SQLAlchemy definitions for medications, medication terms, evidence passages, and medication mentions. |
| `app/services/` | Project behavior grouped into pipeline, terminology, retrieval, and agentic workflow services. |
| `app/services/datawork/` | Offline openFDA label discovery, audits, extraction, diagnostics, and PostgreSQL import scripts. Generated JSON/JSONL/CSV products may also appear beside these scripts and are local data, not source modules. |
| `app/services/terminology/` | RxNorm flat-file loading, medication phrase matching, and manual review sample generation. |
| `app/services/retrieval/` | PostgreSQL/Qdrant evidence retrieval, vector indexing, evidence verification, and retrieval evaluation. |
| `app/services/agentic/` | LangGraph retrieval/verification/report-or-abstain workflow and its API evaluation script. |
| `app/tools/` | Database setup and small developer-facing inspection utilities. |
| `app/tools/migrations/` | Hand-applied SQL schema migrations; `create_tables.py` does not replace these for existing databases. |
| `data/` | Local source and derived datasets. This folder is ignored by Git; current expected subfolders are `raw/rxnorm/`, `raw/openfda/` when FDA exports are placed there, `processed/medication_dictionary/`, and `processed/medication_matches/`. |
| `evals/` | JSON fixtures for retrieval and LangGraph workflow smoke evaluations. |
| `tests/` | Automated FastAPI health/OpenAPI tests. Current tests do not cover the data pipeline or clinical behavior. |
| `.git/` | Git repository metadata, not application code. |
| `.venv/`, `.venv312/` | Local Python environments, when present; excluded from source documentation and version control. |
| `.ruff_cache/`, `__pycache__/` | Generated lint and Python bytecode caches. |
| `medguard_ai.egg-info/` | Generated package-install metadata, not maintained source. |

The folders `.venv/`, `.venv312/`, `.ruff_cache/`, `__pycache__/`, and `medguard_ai.egg-info/` are machine-generated or environment-specific. Their presence can vary between checkouts. The source-file inventory below covers the maintained project files rather than enumerating every generated cache or installed package file.

## 8. File-by-file guide

### Application package

| File | Role |
| --- | --- |
| `app/__init__.py` | Marks the top-level application package. |
| `app/main.py` | Creates FastAPI app metadata, mounts evidence and analysis routers, and defines `/` and `/health`. |
| `app/api/__init__.py` | Package initializer for HTTP route modules. |
| `app/api/evidence.py` | Defines the evidence request schema, validation rules, database-session dependency, and `POST /evidence/search`. |
| `app/api/analysis.py` | Defines `POST /analysis/run`, delegates to the workflow, and maps database/dependency/runtime errors to HTTP responses. |
| `app/core/__init__.py` | Package initializer for shared infrastructure. |
| `app/core/database.py` | Loads `.env`, requires `DATABASE_URL`, constructs SQLAlchemy engine/session factory and declarative `Base`, and has a simple connection check. |

### SQLAlchemy models and tools

| File | Role |
| --- | --- |
| `app/models/__init__.py` | Imports and re-exports ORM models so their tables register with shared metadata. |
| `app/models/medication.py` | Defines the canonical medication table keyed by RxCUI. |
| `app/models/medication_term.py` | Defines RxNorm/source medication terms and their medication foreign key/uniqueness. |
| `app/models/evidence.py` | Defines FDA evidence passage records and source/version fields. |
| `app/models/medication_mention.py` | Defines passage-to-medication mention links, matched span details, and foreign keys. |
| `app/tools/__init__.py` | Package initializer for command-line data/database utilities. |
| `app/tools/create_tables.py` | Creates missing ORM tables using `Base.metadata.create_all`; does not alter existing tables. |
| `app/tools/inspect_jsonl.py` | Prints the first nonempty record from configured RxNorm, candidate, and match JSONL inputs for shape inspection. |
| `app/tools/migrations/001_widen_evidence_passage_columns.sql` | Widens `source_record_id` and `version` columns to `TEXT` to accommodate source IDs/version strings. |
| `app/tools/migrations/002_evidence_retrieval_indexes.sql` | Adds indexes for case-normalized term lookup and English PostgreSQL full-text search. |

### Data extraction and import (`app/services/datawork/`)

| File | Role |
| --- | --- |
| `app/services/__init__.py` | Package initializer for service modules. |
| `app/services/datawork/paths.py` | Defines project/datawork roots and finds local FDA export JSON files across supported directories. |
| `app/services/datawork/audit_labels.py` | Streams FDA exports and summarizes the presence of selected label sections. |
| `app/services/datawork/audit_interactions.py` | Audits label IDs and interaction-section coverage and prints examples. |
| `app/services/datawork/audit_evidence_quality.py` | Summarizes interaction evidence availability, identity metadata, lengths, and examples. |
| `app/services/datawork/check_interaction_text.py` | Checks candidate interaction text for empty/whitespace content and missing product identity fields. |
| `app/services/datawork/inspect_missing_identity.py` | Prints diagnostic examples for passages whose records lack selected structured identity fields; keyword patterns are exploratory. |
| `app/services/datawork/extract_evidence.py` | Extracts selected safety sections and source/product metadata into broad evidence JSONL; separate from the current interaction import path. |
| `app/services/datawork/extract_interaction_candidates.py` | Extracts nonempty FDA interaction sections with label/product metadata and limited class-term pattern flags into candidate JSONL. |
| `app/services/datawork/audit_interaction_candidates.py` | Audits generated candidate JSONL for duplicate/missing IDs, identity-field coverage, malformed lines, passage sizes, and pattern counts. |
| `app/services/datawork/inspect_unidentified_candidates.py` | Writes a sample CSV of candidates without structured product identity for manual inspection. |
| `app/services/datawork/check_version_lengths.py` | Reports long FDA version strings that could violate an older database column width. |
| `app/services/datawork/import_to_postgres.py` | Imports RxNorm concepts/terms, candidate passages, and matched mentions into PostgreSQL in batches; supports mention refresh mode and schema preflight. |

### RxNorm terminology (`app/services/terminology/`)

| File | Role |
| --- | --- |
| `app/services/terminology/rxnorm_loader.py` | Reads English, non-suppressed `RXNCONSO.RRF` rows and writes a normalized JSONL term dictionary and summary report. It does not currently call RxNorm APIs or use the relationship/attribute RRF files. |
| `app/services/terminology/medication_matcher.py` | Uses FlashText keyword matching on candidate passage text against selected RxNorm term types; emits matched mentions and preserves unmatched/unresolved terms. Includes reviewed term exclusions/context suppressions. |
| `app/services/terminology/create_matching_review_sample.py` | Produces a seeded, balanced manual-review CSV with matched, unresolved, and unmatched passage groups and context around the selected mention. |

### Evidence retrieval (`app/services/retrieval/`)

| File | Role |
| --- | --- |
| `app/services/retrieval/__init__.py` | Package initializer for retrieval modules. |
| `app/services/retrieval/evidence_retriever.py` | Resolves exact term names to RxCUIs, builds medication-filtered PostgreSQL queries, queries Qdrant when requested, validates vector passage IDs in PostgreSQL, fuses ranks, deduplicates source-version text, prepares excerpts/citations, and calls the verifier. |
| `app/services/retrieval/evidence_verifier.py` | Applies heuristic checks for medication coverage, interaction language, traceable source, direct/class/co-mention scope, and a possible lexical conflict. Always marks outputs as requiring human review and does not state a clinical conclusion. |
| `app/services/retrieval/qdrant_store.py` | Reads Qdrant settings, lazily creates/caches a Qdrant client, applies RxCUI payload filters, performs semantic search, and collapses chunk hits to ranked passage IDs. |
| `app/services/retrieval/index_evidence_vectors.py` | Reads PostgreSQL passages and linked RxCUIs, chunks/embeds them, creates the configured Qdrant collection/index, and uploads points; `--recreate` replaces the collection. |
| `app/services/retrieval/evaluate_evidence_retrieval.py` | Calls the running API for retrieval fixtures, checks statuses/source IDs/resolution/verifier output, reports Hit@10, and optionally enforces usable vector results with `--require-vector`. |

### LangGraph workflow (`app/services/agentic/`)

| File | Role |
| --- | --- |
| `app/services/agentic/__init__.py` | Package initializer for agent/workflow code. |
| `app/services/agentic/evidence_workflow.py` | Builds a LangGraph state machine for retrieve → verify → report/abstain, with one bounded query-broadening retry and preserved medication filters. It is deterministic and contains no LLM node. |
| `app/services/agentic/evaluate_evidence_workflow.py` | Calls the running `/analysis/run` route and checks expected status, attempt count, and retry behavior for workflow fixtures. |

### Evaluations and tests

| File | Role |
| --- | --- |
| `evals/evidence_retrieval_cases.json` | Fixed retrieval cases for warfarin/ibuprofen bleeding risk, finerenone/CYP3A4, warfarin/INR monitoring, unresolved medication, and no matching source. Contains expected RxCUIs, source IDs, statuses, and verifier status options. |
| `evals/agent_workflow_cases.json` | Fixed workflow cases for pair retrieval, one retry after a no-hit query, and abstention after unresolved medication. |
| `tests/test_health.py` | FastAPI test-client checks for root, health, and generated OpenAPI metadata. It does not exercise the database, retrieval, vector index, or workflow. |

### Root configuration and documentation

| File | Role |
| --- | --- |
| `README.md` | Short project overview, setup and command guide, current limitations, and primary evaluation instructions. |
| `details.md` | This expanded implementation record and file-by-file guide. |
| `pyproject.toml` | Package metadata, Python 3.12+ requirement, runtime/dev dependencies, package discovery, and pytest/Ruff settings. Qdrant client with FastEmbed is declared here. |
| `uv.lock` | Resolved dependency lock used by the Docker build's `uv sync --locked`. It must be regenerated after dependency changes; the current working tree's Qdrant dependency addition has not yet been reflected here. |
| `requirements-data.txt` | Additional dependencies for offline FDA/data pipeline scripts: `ijson`, `flashtext`, SQLAlchemy, PostgreSQL driver, and dotenv. |
| `.env` | Local, ignored runtime configuration, normally including `DATABASE_URL` and optional Qdrant settings. It can contain credentials and must not be published; this guide does not record its values. |
| `.env.example` | Template for local environment values including Qdrant settings and a commented `DATABASE_URL` example. Copy/configure a real `.env`; the example is not automatically the active environment file. |
| `.gitignore` | Excludes caches, virtual environments, secrets, local datasets, and generated JSON/JSONL/review samples. |
| `.dockerignore` | Keeps local datasets, secrets, caches, Git and editor files out of Docker build context. |
| `Dockerfile` | Builds a Python 3.12 API image, installs locked dependencies and dev extra, copies app/tests, and starts Uvicorn. Because it uses `--locked`, regenerate `uv.lock` before the next image build. |
| `compose.yaml` | Defines the Qdrant service with persistent storage and the API service, publishes their ports, and supplies the internal Qdrant URL plus `DATABASE_URL` to the API container. |
| `import_error.txt` | Local diagnostic log from a prior PostgreSQL import attempt. It is ignored by Git and may contain machine paths or database error details; it is not executable or runtime application input. |

## 9. Local data products and environment

These are local data products, not maintained application source. Their exact presence can change as the pipeline is rerun.

| Local path/name | Role |
| --- | --- |
| `app/services/datawork/drug-label-0001-of-0014.json` through `drug-label-0014-of-0014.json` | Fourteen local openFDA SPL export shards read by audit/extraction scripts. Each numbered file is one part of the same source dataset. |
| `app/services/datawork/interaction_candidates.jsonl` | Generated interaction-text passages and product metadata. It is consumed by medication matching, candidate audits, and the PostgreSQL importer. |
| `app/services/datawork/drug_label_evidence.jsonl` | Broad selected-section output from `extract_evidence.py`; separate from the interaction-only import path. |
| `app/services/datawork/evidence_sample.jsonl` | Local sample/snapshot. No generator for this exact filename is currently present, so its sampling method is not encoded in source. |
| `app/services/datawork/interaction_audit_report.json` | Generated coverage/quality summary for interaction candidates. |
| `app/services/datawork/unidentified_candidates_sample.csv` | Generated sample of candidates lacking structured identity, for manual review. |
| `data/raw/rxnorm/RXNCONSO.RRF` | RxNorm concept/name source currently read by `rxnorm_loader.py`. |
| `data/raw/rxnorm/RXNREL.RRF` and `RXNSAT.RRF` | RxNorm relationship and attribute source files present locally but not consumed by the current loader. |
| `data/processed/medication_dictionary/rxnorm_medication_dictionary.jsonl` | Normalized term dictionary generated from the RxNorm source and read by the matcher. |
| `data/processed/medication_dictionary/rxnorm_loader_report.json` | Counts and diagnostics from the dictionary load. |
| `data/processed/medication_matches/medication_matches.jsonl` | Passage-level medication-term matches, RxCUIs, spans, and resolution metadata used by the importer. |
| `data/processed/medication_matches/medication_matching_report.json` | Counts and diagnostics from a matcher run. |
| `data/processed/medication_matches/matching_review_sample.csv` | Earlier/manual review sample of medication matches. |
| `data/processed/medication_matches/matching_review_sample_balanced.csv` | Balanced matched/unmatched review sample provided for inspection. |
| `data/processed/medication_matches/matching_review_sample_balanced_first_pass.csv` | Earlier first-pass version of the balanced review sample. |
| `data/processed/medication_matches/matching_review_sample_v2.csv` | Current review-sample script output name, containing matched, unresolved, and unmatched passage samples. |
| PostgreSQL rows | Persistent relational copy of medications, terms, evidence passages, and matched mentions. |
| Qdrant collection `medguard_evidence_bge_small_v1` (when indexed) | Derived vector representation of passage chunks and medication RxCUI filters. Rebuildable from PostgreSQL. |

These artifacts can be large or machine-specific and are intentionally not listed as source modules. The `.env` file is local and ignored; do not put credentials into `details.md` or commit `.env`.

## 10. Runtime/setup notes

For local PowerShell use, activate the Python 3.12 virtual environment, install the package dependencies, configure `DATABASE_URL` in `.env`, and run the API with `uvicorn app.main:app --reload`. Qdrant local indexing requires Docker Desktop's engine to be running, Qdrant settings in `.env`, and `docker compose up -d qdrant` before running `python -m app.services.retrieval.index_evidence_vectors`. The first vector operation downloads the embedding model. Restart the API after changing environment variables, then run the retrieval evaluator; include `--require-vector` to make a Qdrant result mandatory.

For full Docker Compose use, configure a database host reachable from the API container. If PostgreSQL runs on Windows host rather than in Compose, `host.docker.internal` is normally the container-visible host name; `localhost` inside the API container refers to that container. Regenerate the lock with `uv lock` after dependency edits before using the locked Docker build.

## 11. Next steps, in a sensible order

1. Finish local Qdrant setup: ensure the actual `.env` contains `QDRANT_URL=http://localhost:6333`, start Docker Desktop/Qdrant, run the vector indexer, and pass retrieval evaluation with `--require-vector`.
2. Reconcile offline matcher and PostgreSQL counts after finalizing/reviewing the current matching output. Keep sample review evidence separate from full-corpus accuracy claims.
3. Improve retrieval evaluation beyond the small hand-authored set: more medications, misspellings/brand-vs-ingredient inputs, query variants, no-hit cases, and rank metrics such as MRR/nDCG in addition to Hit@10.
4. Add reviewed evidence extraction and provenance/status rules before expanding label sections or adding external sources.
5. Add an explicit patient-context schema and safety behavior only after the evidence/interaction model and requirements are defined and reviewed.
6. Build the medication/evidence knowledge graph and a GraphRAG path if required by the course scope; currently neither Neo4j nor graph retrieval exists.
7. Add LLM-driven tool selection and evidence synthesis only with a source-grounded verifier, explicit abstention behavior, and evaluation coverage. The current LangGraph state machine is an orchestration baseline, not yet an LLM agentic cycle.

## 12. Safety and interpretation

Extracted text, keyword matches, RxNorm name matches, vector similarity, and verifier statuses are retrieval signals. They are not clinically validated interaction labels. Label passages may be indirect, outdated, class-level, or mention drugs without describing a harmful interaction. All returned candidates require qualified human review, and the current project must not be used to make patient-care decisions.
