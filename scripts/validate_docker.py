"""Build and validate an isolated Docker Compose stack, then clean it up."""

import os
import re
import secrets
import shutil
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def main():
    docker = shutil.which("docker.exe" if os.name == "nt" else "docker")
    if not docker:
        raise SystemExit("Docker CLI not found. Start Docker Desktop or Docker Engine.")
    try:
        subprocess.run(
            [docker, "version", "--format", "{{.Server.Version}}"],
            check=True,
            timeout=30,
        )
        subprocess.run([docker, "compose", "version"], check=True, timeout=30)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise SystemExit("Docker Engine and Compose must be running.") from exc

    token = uuid4()
    project_name = "medguard-validation-" + token.hex[:12]
    settings = {
        "APP_NAME": "MedGuard AI Validation",
        "APP_ENV": "test",
        "LOG_LEVEL": "INFO",
        "MEDGUARD_MODE": "demo",
        "MEDGUARD_API_KEY": secrets.token_hex(32),
        "NEO4J_PASSWORD": secrets.token_hex(24),
        "MEDGUARD_LABEL_INDEX": "",
        "PUBMED_EMAIL": "",
    }
    # Explicit validation credentials override any host .env or exported variables.
    environment = {**os.environ, **settings}

    with tempfile.TemporaryDirectory(prefix="medguard-compose-") as directory:
        env_file = Path(directory) / "validation.env"
        env_file.write_text(
            "\n".join(f"{key}={value}" for key, value in settings.items()) + "\n",
            encoding="utf-8",
        )
        command = [
            docker,
            "compose",
            "--project-name",
            project_name,
            "--project-directory",
            str(ROOT),
            "--env-file",
            str(env_file),
            "-f",
            str(ROOT / "compose.yaml"),
            "-f",
            str(ROOT / "compose.validation.yaml"),
        ]

        def run(*args, capture=False, check=True, timeout=600):
            return subprocess.run(
                [*command, *args],
                cwd=ROOT,
                env=environment,
                check=check,
                timeout=timeout,
                text=True,
                capture_output=capture,
            )

        try:
            run("config", "--quiet")
            run("up", "--detach", "--build", "--wait", "--wait-timeout", "240")
            run("ps")
            demo = run(
                "exec",
                "-T",
                "api",
                "python",
                "-m",
                "scripts.smoke_test",
                capture=True,
                timeout=90,
            )
            print(demo.stdout, end="")
            identifier = re.search(r"SESSION_ID=([0-9a-f-]{36})", demo.stdout)
            if identifier is None:
                raise RuntimeError("Smoke test did not return a session identifier.")
            run(
                "exec",
                "-T",
                "api",
                "python",
                "-m",
                "scripts.check_neo4j",
                "--phase",
                "seed",
                "--token",
                str(token),
                timeout=90,
            )

            # Stop and restart both services, retaining validation-specific volumes.
            run("stop", timeout=120)
            run("up", "--detach", "--wait", "--wait-timeout", "240")
            run(
                "exec",
                "-T",
                "api",
                "python",
                "-m",
                "scripts.smoke_test",
                "--session-id",
                identifier.group(1),
                timeout=90,
            )
            run(
                "exec",
                "-T",
                "api",
                "python",
                "-m",
                "scripts.check_neo4j",
                "--phase",
                "verify",
                "--token",
                str(token),
                timeout=90,
            )

            print(
                "PASS: Docker build, health, API, Neo4j and volume restart persistence."
            )
        except Exception:
            run("ps", check=False, timeout=30)
            run("logs", "--tail", "60", check=False, timeout=30)
            raise
        finally:
            # Remove only this unique test project's containers and volumes.
            run("down", "--volumes", "--remove-orphans", check=False, timeout=120)


if __name__ == "__main__":
    main()
