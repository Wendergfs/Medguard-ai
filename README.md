# MedGuard AI

MedGuard AI is an academic, evidence-grounded medication research prototype. It combines hybrid FDA-label retrieval, a LangGraph agentic workflow, grounded RAG answers with citations, an MCP-compatible tool server, reproducible retrieval/generation benchmarks, and a responsive web workspace in one FastAPI application.

> **Scope:** research prototype, not a medical device. The system retrieves and cites source passages; it does not verify clinical conclusions, provide dosage guidance, or support patient-specific decisions. Human review is always required.

## Professor requirements → implementation

| Mandatory feature | Where it lives |
| --- | --- |
| **Document management** (RAG, metadata, citation, documentation) | `app/services/rag/generator.py`, `app/models/evidence.py`, `app/services/retrieval/`, `docs/` — chunked FDA passages with source metadata, hybrid lexical/vector retrieval, numbered `[n]` citations resolving to source URLs, and architecture/feature docs. |
| **Tool calling / MCP** | `app/services/agentic/tools.py`, `app/mcp/server.py`, `app/api/mcp.py` — four callable tools used by the agent, exposed as MCP JSON-RPC (`initialize`, `tools/list`, `tools/call`, `ping`) at `POST /mcp`. |
| **Framework usage** (LangChain / LangGraph) | `app/services/agentic/evidence_workflow.py` — LangGraph state graph with retrieve → use tools → verify → (bounded retry) → report/abstain → generate. |
| **Benchmarking** (retrieval + generation) | `app/services/evaluation/`, `evals/` — Hit@10, Recall@10, Precision@10, MRR, nDCG@10; citation precision/recall, groundedness, answer relevance, abstention accuracy. |
| **Web interface** | `frontend/` — dependency-free responsive HTML/CSS/JS workspace served at `http://127.0.0.1:8000/workspace`. |

See [docs/FEATURES.md](docs/FEATURES.md) for the detailed mapping and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for design notes.

## Quick start (no database, no API key)

Python 3.12 is required. The bundled synthetic fixture in `data/demo/evidence.json` makes the entire stack work offline.

```powershell
py -3.12 --version
uv sync --extra dev
uv run uvicorn app.main:app --reload
```

Open the entry page at <http://127.0.0.1:8000/home> and choose one of two views:

- **Ask MedGuard (user app):** <http://127.0.0.1:8000/app> — a minimal interface with a question box, a grounded answer with clickable `[n]` citations and the source passages.
- **Research workspace:** <http://127.0.0.1:8000/workspace> — the technical control panel with raw evidence search, tools/MCP, runtime status and benchmarks.

Other URLs: **API docs** <http://127.0.0.1:8000/docs> · **Health** <http://127.0.0.1:8000/health>.

For a quick check, enter `warfarin, ibuprofen` and `bleeding risk` in the user app. In the workspace, **Benchmarks → Run all** reproduces the reported metrics.

`MEDGUARD_DATA_SOURCE` controls the source: `auto` (default: PostgreSQL if reachable, otherwise demo), `demo`, or `database`. Generation uses a deterministic extractive fallback unless an OpenAI-compatible endpoint is configured.

### Optional LLM generation

```text
MEDGUARD_LLM_BASE_URL=https://api.openai.com/v1
MEDGUARD_LLM_API_KEY=<your key>
MEDGUARD_LLM_MODEL=gpt-4o-mini
```

With these set, answers are produced by the model under a strictly grounded prompt; the same citation validation and fallback apply. Without them, answers are extracted verbatim from retrieved passages with inline citations.

## Project structure

```text
Medguard-ai/
├── app/
│   ├── main.py                      # FastAPI app, security headers, workspace serving
│   ├── api/                         # evidence, analysis, rag, mcp, system routes
│   ├── core/                        # database, data-source selection, settings
│   ├── models/                      # SQLAlchemy medication and evidence models
│   ├── services/
│   │   ├── agentic/                 # LangGraph workflow and tool registry
│   │   ├── rag/                     # grounded answer generation
│   │   ├── retrieval/               # hybrid search, verifier, vector indexing, eval
│   │   ├── evaluation/              # retrieval + generation benchmark
│   │   ├── terminology/             # RxNorm dictionary and matching
│   │   └── datawork/                # standalone FDA label audit/extract scripts
│   ├── mcp/                         # MCP-compatible JSON-RPC tool server
│   └── tools/                       # table creation, migrations, JSONL utilities
├── frontend/                        # web workspace (HTML, CSS, JS)
├── docs/                            # architecture and requirement mapping
├── data/
│   ├── demo/evidence.json           # synthetic offline demonstration passages
│   ├── raw/openfda/                 # local FDA label exports (gitignored)
│   └── processed/                   # generated RxNorm/match outputs (gitignored)
├── evals/                           # retrieval + generation case sets
├── tests/                           # health and workspace integration tests
├── compose.yaml                     # API + Qdrant services
├── Dockerfile
├── pyproject.toml / uv.lock
└── README.md
```

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/` / `/health` / `/ready` | Service information and readiness. |
| `GET` | `/home` | Entry page to choose the user app or the research workspace. |
| `GET` | `/app` | Minimal end-user interface for questions and cited answers. |
| `GET` | `/workspace` | Full research workspace (tools, MCP, benchmarks, status). |
| `POST` | `/evidence/search` | Hybrid lexical/vector passage retrieval with metadata and verification. |
| `POST` | `/analysis/run` | Full LangGraph workflow (retrieve, tools, verify, report/abstain, generate). |
| `POST` | `/rag/query` | Retrieval + tool calls + grounded answer with `[n]` citations. |
| `GET` | `/rag/tools` | Tool catalogue. |
| `POST` | `/rag/tools/call` | Invoke a registered tool directly. |
| `POST` | `/mcp` | MCP-compatible JSON-RPC tool server. |
| `GET` | `/mcp/tools` | Human-readable MCP tool catalogue. |
| `GET` | `/api/status` | Runtime configuration summary. |
| `POST` | `/api/benchmark` | Run `retrieval`, `generation` or `all`. |

Example `/rag/query` body:

```json
{
  "medications": ["warfarin", "ibuprofen"],
  "query": "bleeding risk",
  "match_all_medications": false,
  "limit": 10
}
```

## How retrieval and generation work

Evidence passages are FDA drug-label interaction text with metadata (`source_record_id`, `effective_time`, `version`, brand/generic names, class terms, `extraction_status`). Exact RxNorm term resolution links medications to passages. When Qdrant is indexed, PostgreSQL full-text rankings and FastEmbed (`BAAI/bge-small-en-v1.5`, 384 dimensions) semantic rankings are fused with reciprocal-rank fusion; otherwise lexical retrieval is used. The vector collection is derived data and can be rebuilt from PostgreSQL.

The verifier reports medication coverage, interaction language, direct-pair/class-level/co-mention scope, source traceability and a lexical conflict flag. It never asserts a clinical conclusion. The generator turns retrieved passages into a short answer where every factual sentence ends in a citation marker; markers are validated against the citation list, and insufficient or unresolved cases abstain.

The LangGraph workflow is deterministic about routing and tool selection. It performs one bounded query-broadening retry when a query returns no passages, preserving medication and match-all filters.

## Benchmarking

```powershell
python -m app.services.evaluation.benchmark --suite all
python -m app.services.evaluation.benchmark --suite retrieval --output evals/latest_benchmark.json
```

Current synthetic demo results (`5` retrieval cases, `5` generation cases):

| Suite | Metrics |
| --- | --- |
| Retrieval | Hit@10 1.0000 · Recall@10 1.0000 · Precision@10 0.6667 · MRR 0.8333 · nDCG@10 0.8770 · status/verification/negative-control accuracy 1.0000 |
| Generation | Abstention accuracy 1.0000 · citation precision 1.0000 · citation recall 1.0000 · groundedness 1.0000 · answer relevance 1.0000 |

These are pipeline regression checks on synthetic data, **not clinical validation**. Groundedness is a deterministic lexical-support proxy; no LLM judge is used.

There are also two legacy API-driven smoke evaluators:

```powershell
python -m app.services.retrieval.evaluate_evidence_retrieval
python -m app.services.agentic.evaluate_evidence_workflow
```

## Datawork pipeline

The scripts in `app/services/datawork/` inspect openFDA SPL JSON exports and interaction text. They are independent utilities, not part of the request path. Raw `drug-label-*.json` exports belong in `data/raw/openfda/` (the scripts also still accept files in `app/services/datawork/` or the repository root). Install `requirements-data.txt` before running them.

```powershell
python -m pip install -r requirements-data.txt
python app/services/datawork/audit_labels.py
python app/services/datawork/extract_interaction_candidates.py
python -m app.services.terminology.rxnorm_loader
python -m app.services.terminology.medication_matcher
python -m app.services.terminology.create_matching_review_sample
```

To use PostgreSQL instead of the demo fixture, set `DATABASE_URL`, create tables with `python -m app.tools.create_tables`, apply the SQL files in `app/tools/migrations/`, then run `python -m app.services.datawork.import_to_postgres`. Regenerate the vector index with `python -m app.services.retrieval.index_evidence_vectors --recreate` after starting Qdrant via `docker compose up -d qdrant`.

## Tests and code quality

```powershell
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

All three currently pass (`11` tests). `uv.lock` is regenerated with `uv lock` and is consistent with `pyproject.toml`.

## Safety and limitations

- Synthetic demo passages and extracted candidates are not validated drug information.
- Citation URLs point to public FDA label records; the demo fixture's URLs are illustrative.
- The verifier performs lexical coverage checks only; it cannot confirm interactions or resolve conflicting clinical guidance.
- Generated answers are grounded in retrieved text but may still omit context. Always inspect the cited passages.
- No patient information should be entered anywhere in the application.
