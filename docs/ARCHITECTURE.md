# Architecture and design

## Components

```mermaid
flowchart TD
    A["Web workspace / API client"] --> B["FastAPI app/main.py"]
    B --> C["Evidence API / RAG API / MCP endpoint"]
    C --> D["Source selection: PostgreSQL+Qdrant or demo fixture"]
    D --> E["LangGraph workflow"]
    E --> F["Tool registry (4 tools)"]
    E --> G["Verification + bounded retry"]
    G --> H["Grounded generator (LLM or extractive)"]
    H --> I["Answer with [n] citations"]
    B --> J["Benchmark runner"]
    J --> K["Retrieval + generation metrics"]
```

## Data flow

1. **Normalization.** Input names are resolved against RxNorm terms in PostgreSQL, or against the small dictionary in `data/demo/evidence.json` in demo mode. Unresolved inputs are reported, never guessed.
2. **Retrieval.** `search_with_source()` dispatches to the database retriever or the demo retriever. Both return the same response shape: resolved medications, evidence list, status, retrieval metadata and verification.
3. **Tool use.** The LangGraph `use_tools` node calls `coverage_summary` and `citation_format` on the retrieval result.
4. **Verification and routing.** The verifier checks medication coverage, interaction language, scope and source traceability. The graph routes to report, abstention or one query-broadening retry.
5. **Generation.** `generate_grounded_answer()` numbers the citations, produces an answer and validates that every marker refers to an existing citation. Insufficient or unresolved cases abstain.
6. **Presentation.** The web workspace renders the answer, citations, raw passages, verification, workflow trace, tool catalogue, MCP endpoint and benchmark metrics.

## Source selection

`app/core/data_source.py` resolves `MEDGUARD_DATA_SOURCE`:

- `demo` — always use the tracked synthetic fixture.
- `database` — always use PostgreSQL/Qdrant.
- `auto` (default) — use PostgreSQL only if `DATABASE_URL` is set and reachable within a short timeout; otherwise fall back to demo.

`app/core/database.py` no longer raises at import when `DATABASE_URL` is absent, so `/health`, `/ready`, the workspace and the benchmarks always load.

## Generation modes

- **Extractive (default).** Sentences are selected from retrieved excerpts by overlap with the query/medications and interaction language, then annotated with citation markers. Fully deterministic and offline.
- **OpenAI-compatible.** When `MEDGUARD_LLM_BASE_URL` and `MEDGUARD_LLM_API_KEY` are set, a low-temperature chat completion is requested with a strict grounding prompt. Failures fall back to extractive generation and record `fallback_reason`.

Neither mode asserts a clinical conclusion. `clinical_conclusion` is always `null` and `requires_human_review` is always true.

## MCP design

The tool registry is the single source of truth. The LangGraph node and the MCP endpoint call the same Python functions. MCP is exposed over HTTP JSON-RPC (no extra dependency), implementing the standard handshake and tool methods. `structuredContent` carries the raw tool result for clients that support it.

## Benchmark methodology

Retrieval and generation benchmark cases call the same search/generation functions as the API, so there is no divergence between evaluated and served code. Metrics are computed over positive cases; abstention and no-source cases are scored separately as negative controls, avoiding artificial inflation or deflation. Groundedness is a lexical-support proxy (share of answer terms found in cited excerpts), not an LLM judge. Every report states that the suite is a synthetic regression set.

## Safety boundaries

- No patient data is collected or stored; inputs are public medication names.
- Citation URLs are validated in the UI before being rendered as links.
- The workspace is same-origin with a restrictive Content-Security-Policy.
- Demo passages are explicitly synthetic and must not be used for clinical decisions.
