import json
from pathlib import Path

import pytest

from app.services.evaluation.metrics import Case, evaluate, recall_at_k


def test_duplicates_misses_abstention():
    cases = [
        Case(["x", "x", "a", "a", "b"], ["b", "a", "a"], False, "passage"),
        Case([], ["a"], True, "passage"),
        Case(["x"], [], True, "passage"),
    ]
    r = evaluate(cases, source="synthetic")
    m = r["metrics"]
    assert m["Recall@1"] == 0 and m["Recall@3"] == m["Recall@10"] == 0.5
    assert m["Precision@5"] == 0.2 and m["Hit@3"] == 0.5 and m["MRR"] == 0.25
    assert m["nDCG@3"] == pytest.approx(0.3467132)
    assert r["negative_empty_rate"] == 0 and r["negative_abstention_rate"] == 1
    assert (
        evaluate(cases, source="synthetic", ks=(1,), depth=1)["metrics"]["MRR@1"] == 0
    )
    assert evaluate(cases[-1:], source="synthetic")["metrics"] == {}
    with pytest.raises(ValueError):
        recall_at_k([], [])
    with pytest.raises(ValueError):
        evaluate(cases + [Case([], [], True, "document")], source="synthetic")


def test_rayen_synthetic_reference_integrity():
    def load(name):
        return json.loads(
            (
                Path(__file__).parent
                / "fixtures"
                / "rayen_synthetic"
                / (name + ".json")
            ).read_bytes()
        )

    ids = {p["source_record_id"] for p in load("evidence")["passages"]}
    assert len(load("agent_workflow_cases")) == 3
    for c in load("generation_cases"):
        assert set(c["expected_citation_source_ids"]) <= ids
    cases = []
    for c in load("evidence_retrieval_cases"):
        relevant = c["expected_source_record_ids"]
        assert set(relevant) <= ids
        cases.append(Case([], relevant, True, "document"))
    r = evaluate(cases, source="synthetic empty ranking")
    assert (r["positives"], r["negative_controls"], r["metrics"]["MRR"]) == (3, 2, 0)
