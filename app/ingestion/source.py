import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

import httpx

from app.core.util import utc_now

FDA = "https://api.fda.gov/drug/label.json"
NAMES = """warfarin ibuprofen metformin amoxicillin sertraline apixaban rivaroxaban
naproxen diclofenac glipizide insulin clarithromycin ciprofloxacin lisinopril
amlodipine digoxin fluoxetine escitalopram atorvastatin simvastatin lithium
methotrexate omeprazole aspirin clopidogrel
dabigatran edoxaban enoxaparin heparin celecoxib indomethacin meloxicam ketorolac
pioglitazone sitagliptin empagliflozin dapagliflozin semaglutide liraglutide
azithromycin doxycycline cephalexin ceftriaxone levofloxacin vancomycin
metronidazole trimethoprim sulfamethoxazole gentamicin erythromycin nitrofurantoin
losartan valsartan enalapril ramipril carvedilol metoprolol propranolol atenolol
furosemide spironolactone hydrochlorothiazide verapamil diltiazem amiodarone
citalopram paroxetine duloxetine venlafaxine bupropion trazodone mirtazapine
rosuvastatin pravastatin lovastatin fenofibrate ezetimibe
pantoprazole famotidine lansoprazole ondansetron levothyroxine prednisone
dexamethasone hydrocortisone albuterol montelukast fluticasone loratadine cetirizine
gabapentin pregabalin lamotrigine carbamazepine phenytoin levetiracetam
tacrolimus cyclosporine allopurinol colchicine acyclovir fluconazole
ketoconazole ritonavir rifampin linezolid acetaminophen tramadol""".split()
PROFILES = {"smoke": 5, "development": 25, "academic": len(NAMES)}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def save(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def read(path):
    return json.loads(path.read_bytes())


def fetch(client, params, run, retries):
    key = os.getenv("OPENFDA_API_KEY")
    for i in range(retries + 1):
        pause = 2**i
        try:
            response = client.get(
                FDA, params={**params, **({"api_key": key} if key else {})}
            )
            if (
                response.status_code == 404
                and response.json().get("error", {}).get("code") == "NOT_FOUND"
            ):
                return response.content, []
            if response.status_code == 429:
                pause = max(pause, int(response.headers.get("Retry-After", "0")))
            response.raise_for_status()
            rows = response.json()["results"]
            if not isinstance(rows, list):
                raise ValueError
            return response.content, rows
        except (
            httpx.HTTPError,
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
        ) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            reason = f"{type(exc).__name__} {status or ''}".strip()
            run["failures"].append(dict(params=params, reason=reason, time=utc_now()))
            if i == retries or (status and status < 500 and status not in (408, 429)):
                raise RuntimeError(reason) from None
            run["retries"] += 1
            time.sleep(pause)
    raise ValueError("Invalid retries")


def collect(root, run, client):
    cfg = run["config"]
    dest = root / "manifests" / (run["id"] + ".json")
    done = {(p["name"], p["params"]["skip"]): p for p in run["pages"]}
    for name in cfg["names"]:
        for skip in range(0, cfg["limit"], cfg["page_size"]):
            size = min(cfg["page_size"], cfg["limit"] - skip)
            if (name, skip) in done:
                page = done[name, skip]
                if sha((root / page["path"]).read_bytes()) != page["sha256"]:
                    raise ValueError("Damaged checkpoint")
            else:
                params = {
                    "search": (
                        f'(openfda.generic_name:"{name}" '
                        f'OR openfda.brand_name:"{name}")'
                    ),
                    "skip": skip,
                    "limit": size,
                    "sort": "id:asc",
                }
                time.sleep(0.3)
                raw, rows = fetch(client, params, run, cfg["retries"])
                checksum = sha(raw)
                path = Path("raw/openfda") / run["id"] / (uuid4().hex + ".json")
                (root / path).parent.mkdir(exist_ok=True, parents=True)
                (root / path).write_bytes(raw)
                page = dict(
                    name=name,
                    params=params,
                    path=path.as_posix(),
                    sha256=checksum,
                    retrieved=utc_now(),
                    count=len(rows),
                    ids=[r.get("id") if isinstance(r, dict) else None for r in rows],
                )
                run["pages"].append(page)
                save(dest, run)
            if page["count"] < size:
                break
    run["complete"] = True
    save(dest, run)


def records(root, run):
    if not run["complete"]:
        raise ValueError("Resume collection first")
    for page in run["pages"]:
        raw = (root / page["path"]).read_bytes()
        if sha(raw) != page["sha256"]:
            raise ValueError("Checksum mismatch")
        for n, row in enumerate(json.loads(raw).get("results", [])):
            yield row, page, n
