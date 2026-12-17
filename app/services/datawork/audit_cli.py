"""Streaming label metadata audits. No raw clinical passages are exported."""

import argparse
import hashlib
import json
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path

import ijson

SECTIONS = (
    "drug_interactions",
    "warnings",
    "boxed_warning",
    "contraindications",
    "adverse_reactions",
    "indications_and_usage",
)


def strings(value):
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if not isinstance(value, list):
        return []
    return [x.strip() for x in value if isinstance(x, str) and x.strip()]


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def records(path):
    with path.open("rb") as stream:
        yield from ijson.items(stream, "results.item")


def metadata(record):
    openfda = record.get("openfda") or {}
    passages = strings(record.get("drug_interactions"))
    item = {
        "id": str(record.get("id") or ""),
        "set_id": str(record.get("set_id") or ""),
        "effective_time": str(record.get("effective_time") or ""),
        "generic_names": strings(openfda.get("generic_name")),
        "brand_names": strings(openfda.get("brand_name")),
        "rxcui": [x for x in strings(openfda.get("rxcui")) if x.isdigit()],
        "unii": strings(openfda.get("unii")),
        "sections": {key: bool(strings(record.get(key))) for key in SECTIONS},
        "interaction_present": bool(passages),
        "interaction_passage_count": len(passages),
        "interaction_text_length": sum(map(len, passages)),
        "interaction_passage_fingerprints": [sha(text) for text in passages],
        "validation_status": "unreviewed",
    }
    item["identity_present"] = bool(
        item["generic_names"] or item["brand_names"] or item["rxcui"] or item["unii"]
    )
    item["metadata_sha256"] = sha(json.dumps(item, sort_keys=True, ensure_ascii=False))
    return item


def scan(paths):
    """Deduplicate by source record ID with temporary SQLite state."""
    with tempfile.TemporaryDirectory() as temp:
        conn = sqlite3.connect(Path(temp) / "seen.db")
        try:
            conn.execute("CREATE TABLE seen(id TEXT PRIMARY KEY)")
            for path in paths:
                for record in records(path):
                    item = metadata(record)
                    duplicate = False
                    if item["id"]:
                        inserted = conn.execute(
                            "INSERT OR IGNORE INTO seen VALUES (?)", (item["id"],)
                        )
                        duplicate = inserted.rowcount == 0
                    yield path.name, item, duplicate
        finally:
            conn.close()


def audit(paths):
    results = {}
    totals = Counter()
    for filename, item, duplicate in scan(paths):
        file = results.setdefault(filename, Counter())
        checks = {
            "records": 1,
            "missing_record_id": not item["id"],
            "duplicate_record_id": duplicate,
            "identity_present": item["identity_present"],
            "interaction_present": item["interaction_present"],
            "interaction_without_identity": (
                item["interaction_present"] and not item["identity_present"]
            ),
            "interaction_text_length_total": item["interaction_text_length"],
            **{f"section_{k}": value for k, value in item["sections"].items()},
        }
        file.update({key: int(value) for key, value in checks.items()})
        totals.update({key: int(value) for key, value in checks.items()})
    return {
        "scope": "Unreviewed source metadata and text coverage only",
        "files": {name: dict(counts) for name, counts in results.items()},
        "totals": dict(totals),
    }


def extract(paths, target, candidates=False):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=target.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            for filename, item, duplicate in scan(paths):
                if duplicate or not item["id"]:
                    continue
                if candidates and not item["interaction_present"]:
                    continue
                if candidates:
                    item["candidate_kind"] = "interaction_section_present"
                item["source_file"] = filename
                stream.write(json.dumps(item, ensure_ascii=False) + "\n")
                count += 1
        except BaseException:
            stream.close()
            temporary.unlink(missing_ok=True)
            raise
    temporary.replace(target)
    return count


def audit_candidates(path):
    counts = Counter()
    with Path(path).open(encoding="utf-8") as file:
        for line in file:
            item = json.loads(line)
            counts["records"] += 1
            counts["identity_present"] += bool(item.get("identity_present"))
            counts["without_identity"] += not item.get("identity_present")
            counts["interaction_present"] += bool(item.get("interaction_present"))
            counts["passages"] += int(item.get("interaction_passage_count", 0))
            counts["unreviewed"] += item.get("validation_status") == "unreviewed"
    return {"scope": "Metadata coverage only", "counts": dict(counts)}


def unidentified(paths, limit=10):
    samples = []
    for filename, item, _ in scan(paths):
        if item["interaction_present"] and not item["identity_present"]:
            samples.append(
                {
                    "source_file": filename,
                    "id": item["id"],
                    "set_id": item["set_id"],
                    "passage_count": item["interaction_passage_count"],
                    "text_length": item["interaction_text_length"],
                    "fingerprints": item["interaction_passage_fingerprints"],
                    "status": "identity_review_required",
                }
            )
            if len(samples) >= limit:
                break
    return {
        "scope": "Unidentified metadata records; no raw passages",
        "samples": samples,
    }


def main(mode):
    parser = argparse.ArgumentParser(description=f"MedGuard label datawork: {mode}")
    parser.add_argument("--input-dir", type=Path, default=Path("."))
    parser.add_argument("--glob", default="drug-label-*.json")
    parser.add_argument(
        "--input", type=Path, default=Path("interaction_candidates.jsonl")
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be positive")
    if mode == "audit_interaction_candidates":
        result = audit_candidates(args.input)
        output = args.output or Path("interaction_audit_report.json")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    elif mode == "inspect_unidentified_candidates":
        samples = []
        with args.input.open(encoding="utf-8") as file:
            for line in file:
                item = json.loads(line)
                if not item.get("identity_present"):
                    samples.append(
                        {
                            key: item.get(key)
                            for key in (
                                "id",
                                "set_id",
                                "source_file",
                                "interaction_passage_count",
                                "interaction_text_length",
                                "interaction_passage_fingerprints",
                            )
                        }
                    )
                if len(samples) >= args.limit:
                    break
        result = {"scope": "Metadata inspection only", "samples": samples}
    else:
        paths = sorted(args.input_dir.glob(args.glob))
        if not paths:
            parser.error("No label exports matched. Provide --input-dir or --glob.")
        if mode in {"extract_evidence", "extract_interaction_candidates"}:
            candidates = mode == "extract_interaction_candidates"
            output = args.output or Path(
                "interaction_candidates.jsonl"
                if candidates
                else "drug_label_evidence.jsonl"
            )
            result = {
                "written": extract(paths, output, candidates),
                "output": str(output),
                "scope": "Unreviewed metadata records only",
            }
        elif mode in {"inspect_missing_identity", "check_interaction_text"}:
            result = unidentified(paths, args.limit)
            result["audit"] = audit(paths)
        else:
            result = audit(paths)
    if args.output and mode not in {
        "extract_evidence",
        "extract_interaction_candidates",
        "audit_interaction_candidates",
    }:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
