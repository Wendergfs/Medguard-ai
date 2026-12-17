import csv
import json
import random
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]

INPUT_FILE = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "medication_matches"
    / "medication_matches.jsonl"
)

OUTPUT_DIR = PROJECT_ROOT / "data" / "processed" / "medication_matches"
OUTPUT_FILE = OUTPUT_DIR / "matching_review_sample_v2.csv"

MATCHED_PASSAGE_SAMPLE_SIZE = 100
UNRESOLVED_PASSAGE_SAMPLE_SIZE = 25
UNMATCHED_PASSAGE_SAMPLE_SIZE = 25
CONTEXT_CHARACTERS = 180
RANDOM_SEED = 42


def reservoir_add(reservoir, record, seen_count, sample_size):
    if len(reservoir) < sample_size:
        reservoir.append(record)
        return

    replacement_index = random.randrange(seen_count)
    if replacement_index < sample_size:
        reservoir[replacement_index] = record


def matched_context(record, mention):
    text = record.get("source_text", "")
    start = mention.get("start")
    end = mention.get("end")

    if not isinstance(start, int) or not isinstance(end, int):
        return text[: CONTEXT_CHARACTERS * 2 + 1], "", ""

    context_start = max(0, start - CONTEXT_CHARACTERS)
    context_end = min(len(text), end + CONTEXT_CHARACTERS)
    context = text[context_start:context_end]

    if context_start:
        context = "..." + context
    if context_end < len(text):
        context += "..."

    return context, start, end


def concept_summary(concepts):
    return "; ".join(
        "{} | {} | {}".format(
            concept.get("rxcui", ""),
            concept.get("name", ""),
            concept.get("term_type", ""),
        )
        for concept in concepts
    )


def create_review_sample():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(INPUT_FILE)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    random.seed(RANDOM_SEED)

    matched_reservoir = []
    unresolved_reservoir = []
    unmatched_reservoir = []
    matched_seen = 0
    unresolved_seen = 0
    unmatched_seen = 0

    with INPUT_FILE.open("r", encoding="utf-8") as source:
        for line_number, line in enumerate(source, start=1):
            if not line.strip():
                continue

            try:
                record = json.loads(line)
            except json.JSONDecodeError as error:
                raise ValueError(
                    f"Invalid JSON in {INPUT_FILE}, line {line_number}"
                ) from error

            if record.get("medication_mentions"):
                matched_seen += 1
                reservoir_add(
                    matched_reservoir,
                    record,
                    matched_seen,
                    MATCHED_PASSAGE_SAMPLE_SIZE,
                )

            if record.get("unresolved_medication_mentions"):
                unresolved_seen += 1
                reservoir_add(
                    unresolved_reservoir,
                    record,
                    unresolved_seen,
                    UNRESOLVED_PASSAGE_SAMPLE_SIZE,
                )

            if not record.get("medication_mentions") and not record.get(
                "unresolved_medication_mentions"
            ):
                unmatched_seen += 1
                reservoir_add(
                    unmatched_reservoir,
                    record,
                    unmatched_seen,
                    UNMATCHED_PASSAGE_SAMPLE_SIZE,
                )

    fields = [
        "sample_group",
        "source_record_id",
        "effective_time",
        "matched_text",
        "context",
        "start",
        "end",
        "candidate_concepts",
        "unresolved_reason",
        "match_status",
        "review_result",
        "correct_medication",
        "review_notes",
    ]

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()

        for record in matched_reservoir:
            mentions = record["medication_mentions"]
            mention = random.choice(mentions)
            context, start, end = matched_context(record, mention)

            writer.writerow(
                {
                    "sample_group": "matched_passage",
                    "source_record_id": record.get("source_record_id", ""),
                    "effective_time": record.get("effective_time", ""),
                    "matched_text": mention.get("matched_text", ""),
                    "context": context,
                    "start": start,
                    "end": end,
                    "candidate_concepts": concept_summary(mention.get("concepts", [])),
                    "unresolved_reason": "",
                    "match_status": mention.get("match_status", ""),
                    "review_result": "",
                    "correct_medication": "",
                    "review_notes": "",
                }
            )

        for record in unresolved_reservoir:
            mention = random.choice(record["unresolved_medication_mentions"])
            context, start, end = matched_context(record, mention)

            writer.writerow(
                {
                    "sample_group": "unresolved_mention",
                    "source_record_id": record.get("source_record_id", ""),
                    "effective_time": record.get("effective_time", ""),
                    "matched_text": mention.get("matched_text", ""),
                    "context": context,
                    "start": start,
                    "end": end,
                    "candidate_concepts": "",
                    "unresolved_reason": mention.get("reason", ""),
                    "match_status": "unresolved",
                    "review_result": "",
                    "correct_medication": "",
                    "review_notes": "",
                }
            )

        for record in unmatched_reservoir:
            writer.writerow(
                {
                    "sample_group": "unmatched_passage",
                    "source_record_id": record.get("source_record_id", ""),
                    "effective_time": record.get("effective_time", ""),
                    "matched_text": "",
                    "context": record.get("source_text", ""),
                    "start": "",
                    "end": "",
                    "candidate_concepts": "",
                    "unresolved_reason": "",
                    "match_status": "unmatched",
                    "review_result": "",
                    "correct_medication": "",
                    "review_notes": "",
                }
            )

    print("Review sample created:")
    print(f"  Matched passages available: {matched_seen:,}")
    print(f"  Matched passages sampled:   {len(matched_reservoir):,}")
    print(f"  Unresolved passages available: {unresolved_seen:,}")
    print(f"  Unresolved passages sampled:   {len(unresolved_reservoir):,}")
    print(f"  Unmatched passages available: {unmatched_seen:,}")
    print(f"  Unmatched passages sampled:   {len(unmatched_reservoir):,}")
    print(f"  Output: {OUTPUT_FILE}")


if __name__ == "__main__":
    create_review_sample()
