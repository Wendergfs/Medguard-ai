# Version 4 — deployment and troubleshooting

## Recommended Windows path

Install Python 3.12 and use `powershell -NoProfile -File .\start.ps1` from the ZIP root. The script creates .venv, installs hash-pinned dependencies using pip, retains existing .env settings, and launches the backend and frontend on port 8000. The virtual environment and SQLite database are created locally, not distributed.

If port 8000 is already in use, stop the other API or launch `powershell -NoProfile -File .\start.ps1 -Port 8001`. Visit the matching URL. If script execution is blocked, inspect the script and run it with process-local `-ExecutionPolicy Bypass`, or use the manual commands in README. This does not change the system-wide script execution policy.

## Docker preflight

The previous deployment failed even when executing Python from the official python:3.12-slim image. That failure is external to MedGuard's application code. V4 switches the default base to python:3.12-slim-bookworm and installs dependencies directly into the image's Python environment using the locked dependency export. Both choices reduce variables; they cannot fix a broken Docker runtime.

1. Start Docker Desktop.
2. Run `docker run --rm python:3.12-slim-bookworm python --version`.
3. If successful, run `powershell -NoProfile -File .\start-docker.ps1`. The script independently checks the image and waits for Compose services to become healthy.
4. If the official image fails, test `docker run --rm hello-world` and `docker run --rm alpine uname -m`. Restart Docker Desktop as needed. Do not wipe Docker data, reset to factory defaults, or delete volumes as a first response.
5. If another official Python 3.12 Linux image starts successfully, choose it with `powershell -NoProfile -File .\start-docker.ps1 -BaseImage python:3.12-bookworm` (example; test it first). Or use the Docker-free startup path.

## Diagnostics

- `docker compose ps -a`: confirm API and Neo4j status.
- `docker compose logs --tail=100 api`: inspect API errors.
- `docker compose logs --tail=100 neo4j`: inspect graph service errors.
- `Invoke-RestMethod http://127.0.0.1:8000/health`: API process status.
- `Invoke-RestMethod http://127.0.0.1:8000/ready`: configuration/storage/graph readiness.
- 401 on research routes: reconnect with your private API key.
- 503 on readiness: check the response and configuration; live graph outages are surfaced.
- An existing graph volume retains its original Neo4j password. Do not replace .env independently of the database.
- An already running local server or earlier Compose project may occupy port 8000.

## Scope of deployment validation

V4 has a fresh runtime dependency lock and replaces the Docker launch command. A Docker engine is not available in the build environment; running the revised Docker image and PowerShell scripts on Windows remains a user-machine verification step. Native Python runtime and browser checks use the real API and synthetic fixtures, not a fake frontend backend.
