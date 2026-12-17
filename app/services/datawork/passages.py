"""Offline text extraction. Keep V4 metadata-only exports separate."""

import json
import re
from pathlib import Path

from app.services.datawork.audit_cli import records, strings

FIELDS = [
    "active_ingredient",
    "drug_interactions",
    "contraindications",
    "warnings",
    "dosage_and_administration",
    "pregnancy_or_breast_feeding",
]

# Diagnostic patterns only. Expand and validate against a
# medication terminology source before relying on these results.
CLASS_PATTERNS = {
    "CYP3A4 inhibitor": r"\bCYP3A4 inhibitors?\b",
    "CYP3A4 inducer": r"\bCYP3A4 inducers?\b",
    "benzodiazepines": r"\bbenzodiazepines?\b",
    "nitrates": r"\bnitrates?\b",
    "alpha-blockers": r"\balpha[- ]blockers?\b",
    "anthracyclines": r"\banthracyclines?\b",
}

compiled = {
    name: re.compile(pattern, re.IGNORECASE) for name, pattern in CLASS_PATTERNS.items()
}


def passages(paths):
    seen = set()
    for path in paths:
        for record in records(path):
            key = (
                record.get("id"),
                record.get("effective_time"),
                record.get("version"),
            )
            if not key[0] or key in seen:
                continue
            seen.add(key)
            sections = {field: strings(record.get(field)) for field in FIELDS}
            if any(sections.values()):
                yield dict(
                    record_id=key[0],
                    effective_time=key[1],
                    version=key[2],
                    product=record.get("openfda") or {},
                    **sections,
                )


def candidates(paths):
    for item in passages(paths):
        text = " ".join(item["drug_interactions"])
        if not text:
            continue
        yield dict(
            source_record_id=item["record_id"],
            effective_time=item["effective_time"],
            version=item["version"],
            source_text=text,
            extraction_status="unreviewed",
            matched_class_terms=[n for n, p in compiled.items() if p.search(text)],
            **{
                k: strings(item["product"].get(k))
                for k in ("brand_name", "generic_name", "rxcui", "substance_name")
            },
        )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["passages", "candidates"])
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    generate = candidates if args.kind == "candidates" else passages
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as output:
        for row in generate(args.paths):
            print(json.dumps(row, ensure_ascii=False), file=output)
