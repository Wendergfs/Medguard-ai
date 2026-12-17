import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from flashtext import KeywordProcessor

# --------------------------------------------------
# PATHS
# --------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DICTIONARY_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "medication_dictionary"
    / "rxnorm_medication_dictionary.jsonl"
)

# The script checks these common locations.
CANDIDATE_PATHS = [
    PROJECT_ROOT / "data" / "raw" / "openfda" / "interaction_candidates.jsonl",
    PROJECT_ROOT / "app" / "services" / "datawork" / "interaction_candidates.jsonl",
    PROJECT_ROOT / "interaction_candidates.jsonl",
]

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "medication_matches"

OUTPUT_FILE = OUTPUT_DIR / "medication_matches.jsonl"
REPORT_FILE = OUTPUT_DIR / "medication_matching_report.json"


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

# Start with the most useful medication terminology types.
ALLOWED_TERM_TYPES = {
    "IN",  # Ingredient
    "PIN",  # Precise ingredient
    "MIN",  # Multiple ingredients
    "BN",  # Brand name
    "SCD",  # Semantic clinical drug
    "SBD",  # Semantic branded drug
}

# RxNorm concepts whose exact text is not a medication name in context.
NON_MEDICATION_TERMS = {
    "creatinine",
    "glucose",
    "protease",
    "prothrombin",
    "sodium",
}

# Keep substance-type concepts excluded by default. This reviewed SPL term is
# allowed because the FDA passage names the medication product directly.
SPECIAL_TERM_TYPE_OVERRIDES = {
    "omega-3-acid ethyl esters": {"SU"},
}

# These observed phrases refer to a class, not to the medication whose name
# appears as the substring.
CONTEXT_SUPPRESSIONS = {
    "dopamine": re.compile(
        r"\s+(?:(?:receptor)\s+)?agonists?\b",
        re.IGNORECASE,
    ),
    "warfarin": re.compile(
        r"[- ]like\s+(?:drugs?|agents?|anticoagulants?)\b",
        re.IGNORECASE,
    ),
}

# These medication names occur in reviewed FDA passages but have no usable
# concept in the local RxNorm snapshot. Preserve them as unresolved mentions;
# do not invent an RxCUI.
UNRESOLVED_MEDICATION_TERMS = {
    "guanethidine": "No concept found in the loaded RxNorm dictionary.",
    "hydroxyprogesterone caproate": (
        "No concept found in the loaded RxNorm dictionary."
    ),
    "tilade": (
        "Brand term not found in the loaded RxNorm dictionary; "
        "ingredient mapping needs source verification."
    ),
}

MIN_TERM_LENGTH = 3


# --------------------------------------------------
# LOAD RXNORM DICTIONARY
# --------------------------------------------------


def load_rxnorm_dictionary():

    if not DICTIONARY_FILE.exists():
        raise FileNotFoundError(f"RxNorm dictionary not found: {DICTIONARY_FILE}")

    term_to_concepts = defaultdict(list)

    with open(DICTIONARY_FILE, encoding="utf-8") as file:
        for line in file:
            record = json.loads(line)

            term = record["name"].strip()
            normalized_term = term.lower()
            term_type = record["term_type"]
            rxcui = record["rxcui"]

            allowed_for_term = ALLOWED_TERM_TYPES | (
                SPECIAL_TERM_TYPE_OVERRIDES.get(normalized_term, set())
            )
            if term_type not in allowed_for_term:
                continue

            if len(term) < MIN_TERM_LENGTH:
                continue

            if normalized_term in NON_MEDICATION_TERMS:
                continue

            if not rxcui:
                continue

            concept = {
                "rxcui": rxcui,
                "name": term,
                "term_type": term_type,
                "source": record["source"],
            }

            if concept not in term_to_concepts[normalized_term]:
                term_to_concepts[normalized_term].append(concept)

    return term_to_concepts


# --------------------------------------------------
# BUILD SEARCH ENGINE
# --------------------------------------------------


def build_keyword_processor(term_to_concepts):

    processor = KeywordProcessor(case_sensitive=False)

    for term in term_to_concepts:
        processor.add_keyword(term, term)

    return processor


def build_unresolved_keyword_processor():
    processor = KeywordProcessor(case_sensitive=False)
    for term in UNRESOLVED_MEDICATION_TERMS:
        processor.add_keyword(term, term)
    return processor


def is_context_suppressed(term, end, text):
    pattern = CONTEXT_SUPPRESSIONS.get(term.lower())
    return bool(pattern and pattern.match(text[end : end + 64]))


# --------------------------------------------------
# FIND CANDIDATE DATASET
# --------------------------------------------------


def find_candidate_file():

    for path in CANDIDATE_PATHS:
        if path.exists():
            return path

    raise FileNotFoundError(
        "Could not find interaction_candidates.jsonl.\n"
        "Place it in data/raw/openfda/ or update CANDIDATE_PATHS "
        "in medication_matcher.py."
    )


# --------------------------------------------------
# MATCH MEDICATIONS
# --------------------------------------------------


def match_medications():

    print("\nLoading RxNorm terminology...")

    term_to_concepts = load_rxnorm_dictionary()

    print(f"Loaded terminology names: {len(term_to_concepts):,}")

    processor = build_keyword_processor(term_to_concepts)
    unresolved_processor = build_unresolved_keyword_processor()

    print("Medication matching engine ready.")

    input_file = find_candidate_file()

    print(f"\nInput dataset: {input_file}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    total_passages = 0
    passages_with_matches = 0
    passages_without_matches = 0
    passages_with_unresolved_mentions = 0

    total_mentions = 0
    total_unresolved_mentions = 0
    ambiguous_mentions = 0

    matched_term_types = Counter()
    unresolved_term_counts = Counter()
    context_suppressed_counts = Counter()

    with (
        open(input_file, encoding="utf-8") as source,
        open(OUTPUT_FILE, "w", encoding="utf-8") as output,
    ):
        for line in source:
            if not line.strip():
                continue

            record = json.loads(line)

            total_passages += 1

            text = record.get("source_text", "")

            if not text:
                passages_without_matches += 1
                output.write(
                    json.dumps(
                        {
                            "source_record_id": record.get("source_record_id"),
                            "effective_time": record.get("effective_time"),
                            "source_text": "",
                            "medication_mentions": [],
                            "unresolved_medication_mentions": [],
                            "mention_count": 0,
                            "unresolved_mention_count": 0,
                            "matching_status": "unmatched",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                continue

            # Return the matched keyword and its character positions.
            found = processor.extract_keywords(text, span_info=True)

            # Remove duplicate occurrences of the same name
            # within one passage, preserving the first occurrence.
            unique_mentions = {}

            for term, start, end in found:
                key = term.lower()

                if is_context_suppressed(key, end, text):
                    context_suppressed_counts[key] += 1
                    continue

                if key not in unique_mentions:
                    unique_mentions[key] = {
                        "term": term,
                        "start": start,
                        "end": end,
                    }

            medication_mentions = []

            for normalized_term, mention in unique_mentions.items():
                concepts = term_to_concepts[normalized_term]

                # Preserve every possible concept.
                # Never select an arbitrary RxCUI.
                concept_ids = sorted({item["rxcui"] for item in concepts})

                is_ambiguous = len(concept_ids) > 1

                if is_ambiguous:
                    ambiguous_mentions += 1

                for item in concepts:
                    matched_term_types[item["term_type"]] += 1

                medication_mentions.append(
                    {
                        "matched_text": mention["term"],
                        "start": mention["start"],
                        "end": mention["end"],
                        "concepts": concepts,
                        "rxcuis": concept_ids,
                        "match_status": ("ambiguous" if is_ambiguous else "matched"),
                    }
                )

            unresolved_found = unresolved_processor.extract_keywords(
                text,
                span_info=True,
            )
            unresolved_mentions = []
            unique_unresolved = set()

            for term, start, end in unresolved_found:
                key = term.lower()
                if key in unique_unresolved:
                    continue

                unique_unresolved.add(key)
                unresolved_mentions.append(
                    {
                        "matched_text": term,
                        "start": start,
                        "end": end,
                        "match_status": "unresolved",
                        "reason": UNRESOLVED_MEDICATION_TERMS[key],
                    }
                )
                unresolved_term_counts[key] += 1

            if medication_mentions:
                passages_with_matches += 1
                total_mentions += len(medication_mentions)

            else:
                passages_without_matches += 1

            if unresolved_mentions:
                passages_with_unresolved_mentions += 1
                total_unresolved_mentions += len(unresolved_mentions)

            if medication_mentions and unresolved_mentions:
                matching_status = "partially_matched"
            elif medication_mentions:
                matching_status = "matched"
            elif unresolved_mentions:
                matching_status = "unresolved"
            else:
                matching_status = "unmatched"

            result = {
                "source_record_id": record.get("source_record_id"),
                "effective_time": record.get("effective_time"),
                "source_text": text,
                "medication_mentions": medication_mentions,
                "unresolved_medication_mentions": unresolved_mentions,
                "mention_count": len(medication_mentions),
                "unresolved_mention_count": len(unresolved_mentions),
                "matching_status": matching_status,
            }

            output.write(json.dumps(result, ensure_ascii=False) + "\n")

    # --------------------------------------------------
    # REPORT
    # --------------------------------------------------

    report = {
        "input_file": str(input_file),
        "dictionary_file": str(DICTIONARY_FILE),
        "output_file": str(OUTPUT_FILE),
        "total_passages": total_passages,
        "passages_with_matches": passages_with_matches,
        "passages_without_matches": passages_without_matches,
        "passages_with_unresolved_mentions": (passages_with_unresolved_mentions),
        "passage_match_rate": (
            round(passages_with_matches / total_passages * 100, 2)
            if total_passages
            else 0
        ),
        "total_unique_mentions_per_passage": total_mentions,
        "total_unresolved_mentions": total_unresolved_mentions,
        "ambiguous_mentions": ambiguous_mentions,
        "term_type_matches": dict(matched_term_types),
        "allowed_term_types": sorted(ALLOWED_TERM_TYPES),
        "special_term_type_overrides": {
            term: sorted(term_types)
            for term, term_types in SPECIAL_TERM_TYPE_OVERRIDES.items()
        },
        "unresolved_term_counts": dict(unresolved_term_counts),
        "context_suppressed_term_counts": dict(context_suppressed_counts),
        "excluded_non_medication_terms": sorted(NON_MEDICATION_TERMS),
    }

    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4, ensure_ascii=False)

    print("\n========== Medication Matching Report ==========")
    print(f"Total passages:          {total_passages:,}")
    print(f"Passages with matches:   {passages_with_matches:,}")
    print(f"Passages without matches:{passages_without_matches:,}")
    print(f"Passage match rate:      {report['passage_match_rate']}%")
    print(f"Medication mentions:     {total_mentions:,}")
    print(f"Unresolved mentions:     {total_unresolved_mentions:,}")
    print(f"Passages with unresolved:{passages_with_unresolved_mentions:,}")
    print(f"Ambiguous mentions:      {ambiguous_mentions:,}")

    print("\nTerm type matches:")

    for term_type, count in matched_term_types.most_common():
        print(f"  {term_type}: {count:,}")

    print(f"\nOutput: {OUTPUT_FILE}")
    print(f"Report: {REPORT_FILE}")


if __name__ == "__main__":
    match_medications()
