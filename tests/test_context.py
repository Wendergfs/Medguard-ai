from app.services.terminology.medication_matcher import (
    UNRESOLVED_MEDICATION_TERMS,
    build_keyword_processor,
    contextual_matches,
    unresolved_matches,
)


def test_context_confusion_counts():
    processor = build_keyword_processor(["dopamine", "warfarin"])
    cases = [
        ("dopamine receptor agonists", False),
        ("dopamine agonist", False),
        ("warfarin-like drugs", False),
        ("warfarin like agents", False),
        ("Dopamine", True),
        ("warfarin", True),
        ("dopamine agonist and dopamine", True),
        ("warfarin-like drugs and warfarin", True),
        ("other", False),
    ]

    def errors(match):
        return (
            sum(bool(match(s)) and not y for s, y in cases),
            sum(not match(s) and y for s, y in cases),
        )

    assert errors(processor.extract_keywords) == (4, 0)
    assert errors(lambda s: contextual_matches(processor, s)) == (0, 0)


def test_unknowns_do_not_override_dictionary():
    p = build_keyword_processor(UNRESOLVED_MEDICATION_TERMS - {"tilade"})
    result = unresolved_matches(p, "Tilade and Guanethidine")
    assert len(result) == 1 and result[0]["matched_text"] == "Guanethidine"
    assert result[0]["match_status"] == "unresolved" and "rxcui" not in result[0]
