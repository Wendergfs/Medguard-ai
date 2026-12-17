"""Only synthetic records, with no pharmaceutical assertions."""

import json
from unittest.mock import Mock

import pytest
from sqlalchemy.dialects import postgresql

from app.services.datawork import import_to_postgres as db
from app.services.datawork.passages import candidates, passages
from app.services.terminology import medication_matcher as matcher
from app.services.terminology import rxnorm_loader as loader


@pytest.fixture
def sample(tmp_path, monkeypatch):
    label = tmp_path / "labels.json"
    row = dict(
        id="synthetic",
        version="1",
        effective_time="20000101",
        warnings=["Test only"],
        drug_interactions=["Synthetic Alpha twice Alpha"],
    )
    label.write_text(json.dumps(dict(results=[row, row, {"id": "empty"}])))
    docs = list(passages([label]))
    assert len(docs) == 1 and docs[0]["warnings"] == ["Test only"]
    items = list(candidates([label]))
    assert len(items) == 1 and items[0]["extraction_status"] == "unreviewed"
    source = tmp_path / "input.rrf"
    source.write_text(
        "".join(
            "|".join(
                [
                    i,
                    "ENG",
                    "P",
                    "",
                    "",
                    "",
                    "Y",
                    "",
                    "",
                    "",
                    "",
                    "TEST",
                    "IN",
                    "",
                    "Alpha",
                    "",
                    "N",
                    "",
                ]
            )
            + "\n"
            for i in ("101", "102")
        )
    )
    terms = tmp_path / "terms.jsonl"
    data = tmp_path / "items.jsonl"
    data.write_text(json.dumps(items[0]) + "\n")
    matches = tmp_path / "matches.jsonl"
    for module, settings in [
        (
            loader,
            dict(
                INPUT_FILE=source,
                OUTPUT_DIR=tmp_path,
                OUTPUT_JSONL=terms,
                OUTPUT_REPORT=tmp_path / "loader.json",
            ),
        ),
        (
            matcher,
            dict(
                DICTIONARY_FILE=terms,
                CANDIDATE_PATHS=[data],
                OUTPUT_DIR=tmp_path,
                OUTPUT_FILE=matches,
                REPORT_FILE=tmp_path / "matcher.json",
            ),
        ),
        (db, dict(RXNORM_FILE=terms, CANDIDATES_FILE=data, MATCHES_FILE=matches)),
    ]:
        for name, value in settings.items():
            monkeypatch.setattr(module, name, value)
    loader.load_rxnorm()
    matcher.match_medications()
    return json.loads(matches.read_text())


def test_ambiguous_local_match(sample):
    (mention,) = sample["medication_mentions"]
    assert mention["match_status"] == "ambiguous"
    assert mention["rxcuis"] == ["101", "102"]
    assert mention["matched_text"] == "Alpha"
    assert sample["source_text"][mention["start"] : mention["end"]] == "Alpha"


def test_postgres_statements(sample):
    session = Mock()
    db.import_rxnorm(session)
    db.import_evidence(session)
    assert session.execute.call_count == 3
    for call in session.execute.call_args_list:
        assert "ON CONFLICT ON CONSTRAINT" in str(
            call.args[0].compile(dialect=postgresql.dialect())
        )
    assert session.execute.call_args.args[1][0]["source_text"] == sample["source_text"]


def test_malformed_batch(tmp_path):
    path = tmp_path / "invalid.jsonl"
    path.write_text("{}\ninvalid")
    with pytest.raises(ValueError, match="line 2"):
        list(db.read_batches(path))


def test_database_is_opt_in(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="DATABASE_URL"):
        db.evidence_engine()


def test_postgres_roundtrip(sample, monkeypatch):
    """Use a disposable schema on a dedicated test database."""
    import os
    from uuid import uuid4

    from sqlalchemy import text
    from sqlalchemy.orm import Session

    url = os.getenv("MEDGUARD_TEST_DATABASE_URL")
    if not url:
        pytest.skip("MEDGUARD_TEST_DATABASE_URL is unset")
    monkeypatch.setenv("DATABASE_URL", url)
    engine = db.evidence_engine()
    schema = "test_" + uuid4().hex
    with engine.connect() as conn:
        with conn.begin():
            conn.execute(text(f"CREATE SCHEMA {schema}"))
            conn.execute(text(f"SET LOCAL search_path TO {schema}"))
            db.Base.metadata.create_all(conn)
            with Session(conn, join_transaction_mode="create_savepoint") as session:
                for _ in range(2):
                    db.import_rxnorm(session)
                    db.import_evidence(session)
                    db.import_mentions(session)
                assert session.query(db.Medication).count() == 2
                assert session.query(db.MedicationTerm).count() == 2
                assert (
                    session.query(db.EvidencePassage).one().source_text
                    == sample["source_text"]
                )
                assert session.query(db.MedicationMention).count() == 2
            conn.rollback()
    engine.dispose()
