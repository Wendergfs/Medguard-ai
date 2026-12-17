import argparse
import re
from pathlib import Path
from uuid import uuid4

import httpx

from app.core.util import digest, utc_now

from .source import FDA, NAMES, PROFILES, collect, read, save


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices="collect ingest update process replay report validate migrate".split(),
    )
    parser.add_argument("--profile", choices=PROFILES, default="smoke")
    parser.add_argument("--names", nargs="+")
    parser.add_argument("--root", type=Path, default=Path("data"))
    parser.add_argument("--run", type=str)
    parser.add_argument("--limit", type=int, default=1)
    parser.add_argument("--page-size", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=25)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--size", type=int, default=420)
    parser.add_argument("--overlap", type=int, default=60)
    a = parser.parse_args()
    if a.action == "migrate":
        from app.core.database import evidence_engine

        from .migrations import migrate

        migrate(evidence_engine())
        return
    names = list(dict.fromkeys(a.names or NAMES[: PROFILES[a.profile]]))
    if not all(re.fullmatch(r"[a-zA-Z0-9 .'-]{1,100}", n) and n.strip() for n in names):
        parser.error("Invalid medication name")
    if not (
        1 <= a.limit <= 25000
        and 1 <= a.page_size <= 100
        and 0 <= a.overlap < a.size
        and a.timeout > 0
        and 0 <= a.retries <= 8
    ):
        parser.error("Invalid limits. For larger queries use official bulk files.")
    if a.run and not re.fullmatch("[0-9a-f]{32}", a.run):
        parser.error("Expected 32 hex digits")
    if not a.run and a.action in ("validate", "report", "process", "replay"):
        parser.error("--run required")
    rid = a.run or uuid4().hex
    path = a.root / "manifests" / (rid + ".json")
    report = a.root / "reports" / (rid + ".json")
    if a.action == "report":
        print(report.read_text(encoding="utf8"))
        return
    run = (
        read(path)
        if a.run
        else dict(
            id=rid,
            source=FDA,
            started=utc_now(),
            complete=False,
            config=dict(
                profile=a.profile,
                names=names,
                limit=a.limit,
                page_size=a.page_size,
                retries=a.retries,
                timeout=a.timeout,
                size=a.size,
                overlap=a.overlap,
            ),
            pages=[],
            failures=[],
            retries=0,
            normalization={},
        )
    )
    if a.action == "validate":
        from .store import validate

        print(validate(a.root, run))
        return
    if a.action == "replay" and run["complete"]:
        rid = uuid4().hex
        path = a.root / "manifests" / (rid + ".json")
        report = a.root / "reports" / (rid + ".json")
        run = {
            k: run[k]
            for k in ("config", "pages", "complete", "source", "normalization")
        }
        run.update(id=rid, started=utc_now(), replay_of=a.run, failures=[], retries=0)
    if a.action in ("process", "replay") and not run["complete"]:
        parser.error("Incomplete collection")
    run.pop("failure_type", None)
    run["status"] = "running"
    print(rid, flush=True)
    save(path, run)
    try:
        if not run["complete"]:
            with httpx.Client(timeout=run["config"]["timeout"]) as client:
                collect(a.root, run, client)
        run["corpus_version"] = digest(
            [[p["sha256"] for p in run["pages"]], run["config"]]
        )
        if a.action != "collect":
            from .pipeline import process

            process(a.root, run)
        else:
            run["status"] = "collected"
    except BaseException as exc:
        run["status"] = "FAILED"
        run["failure_type"] = type(exc).__name__
        raise
    finally:
        run["finished"] = utc_now()
        run["fetched"] = sum(p["count"] for p in run["pages"])
        run["covered_names"] = sorted({p["name"] for p in run["pages"] if p["count"]})
        run["api_failures"] = len(run["failures"])
        save(path, run)
        save(report, run)
        print(run["status"], run["fetched"], report)


if __name__ == "__main__":
    main()
