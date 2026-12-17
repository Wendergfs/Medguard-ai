# MedGuard AI 4.0 — validation

Date: 17 December 2026.

| Check | Result |
| --- | --- |
| Python 3.12 uv lock and fresh editable installation | Passed |
| Backend pytest suite | 31 passed |
| Ruff lint / format | Passed |
| JavaScript syntax | Passed |
| Isolated Chromium browser workflow against real API | Passed |
| Responsive mobile desktop rendering | Passed; 390px viewport had no horizontal page overflow |
| New package wheel contains dedicated frontend assets | Passed |
| Fresh Python virtual environment with pip --require-hashes | Passed; runtime import and Uvicorn launch command verified |
| Compose main and validation manifests | Parsed successfully |
| Neo4j native integration | V3.1 previously passed; backend graph code unchanged in V4 |
| Docker Engine / Windows PowerShell execution | Not available in build environment; must be checked on target machine |
| Live-source research in V4 | Not re-run; backend adapters unchanged; source availability is external |
| Production or clinical validation | Not performed; reference metadata research only |

## Browser workflow tested

The browser test in `scripts/browser_test.py` launched the actual FastAPI app with a temporary SQLite database, fresh random key and synthetic demo setting. It verified rejection of an invalid key, successful connection, page navigation, submission and completion of a synthetic job, relevance-ranked search, persisted bibliographic selection, review filtering, graph focus and reset, JSON and CSV downloads, audit trail, history filtering, API readiness and disconnect. It reported no JavaScript page errors. No personal data, clinical findings or real drug-use recommendations were used.

Screenshots are in `docs/frontend-*.png`. They depict synthetic research results only.

## Deployment boundary

The original official Python image produced an executable format error in the user's Docker Desktop environment. V4 includes a different default official Python base image, locked system-Python installation and base-image preflight, but runtime repairs cannot be guaranteed externally. The no-Docker launch is intended to bypass that dependency. Native Linux runtime and browser checks were successful; actual Windows execution and Docker container startup are pending.

The V3.1 validation records are kept for historical transparency, not evidence that V4 Docker or Windows execution passed.
