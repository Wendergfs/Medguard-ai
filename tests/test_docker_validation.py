from pathlib import Path
from subprocess import CompletedProcess

from scripts import validate_docker


def test_isolated_docker_validation_sequence(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        if "smoke_test" in " ".join(command):
            return CompletedProcess(
                command,
                0,
                stdout="SESSION_ID=11111111-2222-4333-8444-555555555555\n",
            )
        return CompletedProcess(command, 0, stdout="")

    monkeypatch.setattr(validate_docker.shutil, "which", lambda _: "/fake/docker")
    monkeypatch.setattr(validate_docker.subprocess, "run", fake_run)
    validate_docker.main()
    compose = [x for x in calls if "--project-name" in x]
    assert compose
    projects = {x[x.index("--project-name") + 1] for x in compose}
    assert len(projects) == 1
    assert next(iter(projects)).startswith("medguard-validation-")
    assert any("up" in x and "--build" in x for x in compose)
    assert any("--phase" in x and "seed" in x for x in compose)
    assert any("--phase" in x and "verify" in x for x in compose)
    assert any("--session-id" in x for x in compose)
    assert "down" in compose[-1] and "--volumes" in compose[-1]
    env_path = Path(compose[0][compose[0].index("--env-file") + 1])
    assert not env_path.exists()
