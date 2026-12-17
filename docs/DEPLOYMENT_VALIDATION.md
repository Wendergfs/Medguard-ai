# MedGuard AI 3.1 — infrastructure validation

## What was completed

- Downloaded Neo4j Community 5.26.32 from the official distribution server and verified its published SHA-256 checksum.
- Ran that Neo4j version directly on Java 21 with authenticated Bolt on a localhost test port.
- The Neo4j configuration validator passed. The Python graph adapter successfully created all three uniqueness constraints, performed idempotent writes and retrieved previously indexed references without a new source write.
- The running FastAPI live-source workflow resolved two public research terms, retrieved six openFDA labeling metadata references and ten PubMed metadata references, produced 16 unique reference records, and indexed 16 Neo4j reference edges.
- Both the Neo4j and FastAPI native processes were stopped and restarted with the same databases. The report fingerprint, human reference selection, indexed relationships, and historical graph retrieval were verified after restart.
- Installed the locked runtime dependencies in a clean staging directory, using the Dockerfile's two `uv sync` steps. Ran the resulting runtime-only installation, completed the synthetic API workflow, restarted the API and verified the persisted session and review.
- Downloaded and checksum-verified the official Docker Compose CLI version 5.6.0; `config --quiet` passed for both regular deployment and the isolated integration stack. Rendered configuration confirmed the pinned Neo4j image tag, no published validation ports, and the intended server memory/usage-report settings.
- The Neo4j image tag `neo4j:5.26.32-community` was verified to exist in Docker Hub. The Compose graph version matches the live native database tested.
- The live-mode readiness endpoint now reports HTTP 503 when Neo4j is configured but unreachable, while the API can still report partial research results and the demo/local graph-disabled mode remains available.

## Docker daemon check on your computer

Docker Engine was not available in the development workspace. The standard rootless Docker prerequisites were also missing, so an actual container build/start/volume restart could not be honestly reported as executed there.

On a Docker-capable computer:

```powershell
docker version
docker compose version
python scripts/validate_docker.py
```

The validator must be run from the project directory or invoked via its path. No .env setup is required for the validator: it generates private test credentials. Docker might pull base images and download dependencies. The isolated test has a random project name, no host-published ports, and two dedicated volumes. It exercises:

1. Compose configuration and image build.
2. Container startup and service readiness.
3. Authentication, queue, LangGraph demo workflow, search, human reference review, CSV/JSON export, and graph projection.
4. Real Neo4j constraints, idempotent writes and historical retrieval using an isolated synthetic fixture.
5. Stop/start of both containers while keeping their volumes.
6. Retrieval of the same completed session/review and graph fixture after restart.
7. Removal of only the uniquely named validation stack and its volumes.

A passing run ends with:

```text
PASS: Docker build, health, API, Neo4j and volume restart persistence.
```

The GitHub Actions deployment-integration job runs the same check on its Docker-enabled runner. It is included but has not been run on a remote GitHub runner in this workspace.

After validation, run the ordinary deployment separately:

```powershell
python scripts/init_env.py
docker compose up --build -d
docker compose ps
```

If .env already exists, retain it rather than overwriting existing credentials. This application remains a research prototype. Native integration success and passing Docker checks do not constitute clinical validation.
