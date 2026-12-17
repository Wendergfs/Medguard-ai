from __future__ import annotations

import re


INTERACTION_LANGUAGE = re.compile(
    r"\b(?:interact\w*|concomitant\w*|coadminist\w*|"
    r"co-administ\w*|monitor\w*|contraindicat\w*|avoid\w*|"
    r"inhibit\w*|induc\w*|exposure|bleeding|risk|increase\w*|"
    r"decrease\w*)\b",
    re.IGNORECASE,
)

CLASS_LANGUAGE = re.compile(
    r"\b(?:NSAIDs?|non[- ]?steroidal|drug class|class-specific|"
    r"anticoagulants?|antiplatelet|CYP\d[A-Z0-9]*|"
    r"inhibitors?|inducers?)\b",
    re.IGNORECASE,
)

NO_EFFECT_LANGUAGE = re.compile(
    r"\b(?:no (?:clinically )?(?:significant )?interaction|"
    r"no effect on|did not affect|not clinically significant)\b",
    re.IGNORECASE,
)

RISK_LANGUAGE = re.compile(
    r"\b(?:increase\w*|increased|risk|bleeding|contraindicat\w*|"
    r"avoid|monitor\w*)\b",
    re.IGNORECASE,
)


def _alias_groups(resolved_medications: list[dict]) -> list[set[str]]:
    groups = []
    for medication in resolved_medications:
        aliases = set()
        for candidate in medication.get("candidates", []):
            for name in (
                candidate.get("matched_term"),
                candidate.get("preferred_name"),
            ):
                if name:
                    aliases.add(name.casefold())
        groups.append(aliases)
    return groups


def _all_groups_appear(text: str, alias_groups: list[set[str]]) -> bool:
    normalized_text = text.casefold()
    return bool(alias_groups) and all(
        any(alias in normalized_text for alias in aliases)
        for aliases in alias_groups
    )


def _direct_pair_language(text: str, alias_groups: list[set[str]]) -> bool:
    if len(alias_groups) < 2:
        return False

    # A direct-pair label requires all requested names and interaction language
    # in the same simple sentence. This is deliberately conservative.
    sentences = re.split(r"(?<=[.!?;])\s+|\n+", text)
    for sentence in sentences:
        if (
            _all_groups_appear(sentence, alias_groups)
            and INTERACTION_LANGUAGE.search(sentence)
        ):
            return True
    return False


def _pair_signals(
    text: str,
    alias_groups: list[set[str]],
) -> tuple[bool, bool]:
    if len(alias_groups) < 2:
        return False, False

    relevant_sentences = [
        sentence
        for sentence in re.split(r"(?<=[.!?;])\s+|\n+", text)
        if _all_groups_appear(sentence, alias_groups)
    ]
    has_risk_statement = any(
        RISK_LANGUAGE.search(sentence)
        and not NO_EFFECT_LANGUAGE.search(sentence)
        for sentence in relevant_sentences
    )
    has_no_effect_statement = any(
        NO_EFFECT_LANGUAGE.search(sentence)
        for sentence in relevant_sentences
    )
    return has_risk_statement, has_no_effect_statement


def _evidence_scope(text: str, alias_groups: list[set[str]]) -> tuple[str, bool]:
    all_medications_present = _all_groups_appear(text, alias_groups)
    has_interaction_language = bool(INTERACTION_LANGUAGE.search(text))

    if not all_medications_present:
        return "partial_medication_coverage", has_interaction_language
    if not has_interaction_language:
        return "co_mention_only", False
    if len(alias_groups) < 2:
        return "single_medication_context", True
    if _direct_pair_language(text, alias_groups):
        return "direct_pair_text", True
    if CLASS_LANGUAGE.search(text):
        return "class_level_or_contextual_text", True
    return "co_mention_with_interaction_language", True


def verify_evidence(
    resolved_medications: list[dict],
    evidence_records: list[dict],
) -> tuple[dict, list[dict]]:
    """Check traceability and medication coverage without making a clinical claim."""
    unresolved = [
        medication["input"]
        for medication in resolved_medications
        if medication.get("status") != "resolved"
    ]
    alias_groups = _alias_groups(resolved_medications)
    verified_records = []
    pair_risk_support = False
    pair_no_effect_support = False

    for record in evidence_records:
        source_text = record["source_text"]
        scope, interaction_language_found = _evidence_scope(
            source_text,
            alias_groups,
        )
        source_traceable = bool(
            record.get("source_record_id") and record.get("citation_url")
        )
        record_risk_support, record_no_effect_support = _pair_signals(
            source_text,
            alias_groups,
        )
        pair_risk_support = pair_risk_support or record_risk_support
        pair_no_effect_support = (
            pair_no_effect_support or record_no_effect_support
        )

        verified_records.append(
            {
                "source_record_id": record.get("source_record_id"),
                "evidence_scope": scope,
                "all_requested_medications_present": (
                    scope != "partial_medication_coverage"
                ),
                "interaction_language_found": interaction_language_found,
                "source_traceable": source_traceable,
                "source_review_status": record.get("extraction_status"),
                "requires_human_review": True,
            }
        )

    pair_requested = len(resolved_medications) > 1
    candidate_records = [
        record
        for record in verified_records
        if record["all_requested_medications_present"]
        and record["interaction_language_found"]
        and record["source_traceable"]
    ]

    if unresolved:
        status = "incomplete_medication_resolution"
    elif not evidence_records or not candidate_records:
        status = "insufficient_evidence"
    elif pair_requested:
        scopes = {record["evidence_scope"] for record in candidate_records}
        if pair_risk_support and pair_no_effect_support:
            status = "potentially_conflicting_evidence_requires_review"
        elif "direct_pair_text" in scopes:
            status = "direct_pair_evidence_requires_review"
        elif "class_level_or_contextual_text" in scopes:
            status = "class_level_evidence_requires_review"
        else:
            status = "co_mention_evidence_requires_review"
    else:
        status = "single_medication_evidence_requires_review"

    summary = {
        "status": status,
        "candidate_evidence_count": len(candidate_records),
        "unresolved_medications": unresolved,
        "potential_conflict_flag": bool(
            pair_risk_support and pair_no_effect_support
        ),
        "conflict_check": (
            "pair_sentence_lexical_screen_only_requires_human_review"
            if pair_risk_support and pair_no_effect_support
            else "not_detected_by_lexical_screen"
        ),
        "clinical_conclusion": None,
        "requires_human_review": True,
    }
    return summary, verified_records
