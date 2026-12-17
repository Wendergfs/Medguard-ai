import json
from pathlib import Path

from app.services.datawork.audit_cli import (
    audit,
    audit_candidates,
    extract,
    unidentified,
)

FIXTURE = Path(__file__).resolve().parents[1] / "examples/drug-label-synthetic.json"


def test_streaming_audit():
    result = audit([FIXTURE])
    assert result["totals"]["records"] == 3
    assert result["totals"]["duplicate_record_id"] == 1
    assert result["totals"]["interaction_without_identity"] == 1


def test_metadata_extract(tmp_path):
    output = tmp_path / "candidates.jsonl"
    assert extract([FIXTURE], output, candidates=True) == 2
    items = [json.loads(line) for line in output.read_text().splitlines()]
    assert all(x["validation_status"] == "unreviewed" for x in items)
    assert "Synthetic placeholder for a source section." not in output.read_text()
    assert audit_candidates(output)["counts"]["records"] == 2
    assert len(unidentified([FIXTURE])["samples"]) == 1
