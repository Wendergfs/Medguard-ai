# Mandatory feature mapping

This document maps every required project feature to the concrete code and API that implements it. It is intended to be used directly for a project defense or demonstration.

## 1. Document management (RAG, metadata management, citation, documentation)

**RAG pipeline**

1. Documents are FDA drug-label interaction passages stored in `evidence_passages` (`app/models/evidence.py`). Each row carries `source_record_id`, `effective_time`, `version`, `source_text`, `extraction_status` and a JSON `source_metadata` column with brand/generic names and class terms.
2. `app/services/retrieval/evidence_retriever.py` resolves medication inputs to RxNorm concepts and retrieves passages through PostgreSQL full-text search, optionally fused with Qdrant semantic search (`app/services/retrieval/qdrant_store.py`) using reciprocal-rank fusion.
3. `app/services/retrieval/evidence_verifier.py` checks coverage and provenance.
4. `app/services/rag/generator.py` builds a grounded answer: an OpenAI-compatible model when configured, otherwise a deterministic extractive generator. Every sentence is tied to a numbered `[n]` marker.

**Citations**

- `app/services/agentic/tools.py::citation_format` numbers each retrieved passage with its source ID, label URL, effective date, version and excerpt.
- `app/api/rag.py::rag_query` returns `generation.citations` alongside the answer.
- The web UI renders markers as clickable superscripts that scroll to the matching citation entry.

**Offline documents**

- `data/demo/evidence.json` supplies nine synthetic passages and a small RxNorm dictionary so retrieval, RAG, tools and benchmarks work without infrastructure.

**Documentation**

- `README.md`, `docs/ARCHITECTURE.md` and this file describe the system. FastAPI generates interactive OpenAPI docs at `/docs`.

## 2. Tool calling / MCP

- `app/services/agentic/tools.py` defines four tools with JSON schemas: `rxnorm_resolve`, `evidence_search`, `coverage_summary`, `citation_format`.
- The LangGraph workflow calls `coverage_summary` and `citation_format` in an explicit `use_tools` node (`app/services/agentic/evidence_workflow.py`), and records the called tools in the report.
- `app/mcp/server.py` implements MCP-compatible JSON-RPC 2.0 methods `initialize`, `tools/list`, `tools/call`, `ping` and `notifications/initialized`. Transport is `POST /mcp` (`app/api/mcp.py`). Tool results contain both a text `content` block and `structuredContent`.
- `GET /rag/tools` and `POST /rag/tools/call` provide a simpler HTTP interface to the same registry.

## 3. Framework usage (LangGraph)

`app/services/agentic/evidence_workflow.py` builds a `StateGraph` with:

- State: medications, query, active query, limit, match-all flag, attempt/retry counters, evidence result, route, tool results, report.
- Nodes: `retrieve`, `use_tools`, `verify`, `broaden_search`, `report`, `abstain`.
- Edges: `START → retrieve → use_tools → verify`; conditional routing from `verify` to `broaden_search`, `report` or `abstain`; `broaden_search → verify`; terminal nodes to `END`.
- One bounded retry drops only the free-text query; medication and match-all filters are preserved.

## 4. Benchmarking (retrieval and generation)

- Case sets: `evals/evidence_retrieval_cases.json`, `evals/agent_workflow_cases.json`, `evals/generation_cases.json`.
- Retrieval metrics (`app/services/evaluation/metrics.py`): Hit@K, Recall@K, Precision@K, MRR, nDCG@K, status accuracy, negative-control accuracy.
- Generation metrics: citation precision/recall, lexical groundedness, answer relevance, abstention accuracy.
- Runner: `python -m app.services.evaluation.benchmark --suite all`, or `POST /api/benchmark` from the workspace. The report is JSON and can be written with `--output`.

## 5. Web interface

- `frontend/chooser.html`, `frontend/user.html`, `frontend/index.html`, `frontend/assets/*.css|js` — plain HTML/CSS/JS, no build step, no CDN.
- Served by FastAPI at `/home` (chooser), `/app` (minimal user app) and `/workspace` (research workspace), with `/assets` mounted (`app/main.py`). Security headers and a same-origin CSP are applied by middleware.
- The **user app** shows only a question box, answer with clickable citations, source passages and a short safety note.
- The **research workspace** contains Overview, Ask (RAG), Evidence search, Tools & MCP, Benchmarks and Connection. Both layouts are responsive down to mobile widths.

## Demonstration script

1. Start the app: `uv run uvicorn app.main:app --reload` (no database or key required).
2. Open `http://127.0.0.1:8000/home` and show the two available views. Enter the **user app** first.
3. In the user app, submit `warfarin, ibuprofen` / `bleeding risk` → show the answer, click a `[n]` marker and the source passages.
4. Open the **research workspace** from the header or chooser.
5. **Ask (RAG)** → `warfarin, ibuprofen`, question `bleeding risk` → show answer, `[n]` citation markers, retrieved passages and workflow trace.
6. **Tools & MCP** → show the four tools, call `rxnorm_resolve` with `{"medications":["warfarin"]}`.
7. **Benchmarks** → Run all → show retrieval and generation metrics.
8. **API documentation** → `/docs` → show `/rag/query`, `/mcp`, `/api/benchmark`.
9. Run `python -m app.services.evaluation.benchmark --suite all` in a terminal to show the reproducible CLI report.

All outputs carry research-only disclaimers; no clinical conclusion is produced.
