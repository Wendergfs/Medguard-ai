"""Reference metadata only; never infer or assert a clinical interaction."""

import html
import re
from pathlib import Path
from uuid import UUID

from app.core.util import utc_now
from app.tools.http import PublicHTTP, SourceError

RX = "https://rxnav.nlm.nih.gov/REST"
PUBMED = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
FDA = "https://api.fda.gov/drug/label.json"


def clean_text(value, limit=500):
    return " ".join(html.unescape(str(value or "")).split())[:limit]


def canonical_reference(source, identifier):
    if source == "PubMed" and re.fullmatch(r"\d{1,12}", identifier):
        return f"pubmed:{identifier}", f"https://pubmed.ncbi.nlm.nih.gov/{identifier}/"
    if source == "openFDA":
        try:
            identifier = str(UUID(identifier))
        except (ValueError, TypeError):
            return None
        return (
            f"label:{identifier}",
            "https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=" + identifier,
        )
    return None


def reference(source, identifier, title, date="", **metadata):
    ref = canonical_reference(source, str(identifier))
    if ref is None or not clean_text(title):
        return None
    key, url = ref
    return {
        "key": key,
        "source": source,
        "identifier": str(identifier),
        "title": clean_text(title),
        "date": clean_text(date, 80),
        "url": url,
        "captured_at": utc_now(),
        **metadata,
    }


def demo_ref(identifier, title):
    return {
        "key": f"demo:{identifier}",
        "source": "Synthetic demo",
        "identifier": identifier,
        "title": title,
        "date": "",
        "url": None,
        "captured_at": utc_now(),
        "synthetic": True,
    }


def verify(records, mode):
    """Check record metadata and URL structure. Not content or clinical verification."""
    valid = {}
    rejected = 0
    for item in records:
        if not isinstance(item, dict):
            rejected += 1
            continue
        if mode == "demo" and item.get("synthetic") is True:
            if (
                item.get("source") == "Synthetic demo"
                and item.get("url") is None
                and re.fullmatch(r"demo:[a-z0-9:-]+", str(item.get("key", "")))
                and item.get("title")
            ):
                valid[item["key"]] = item
                continue
        canonical = canonical_reference(
            item.get("source"), str(item.get("identifier", ""))
        )
        if (
            mode == "live"
            and canonical
            and canonical == (item.get("key"), item.get("url"))
            and clean_text(item.get("title"))
            and not item.get("synthetic")
        ):
            valid[item["key"]] = item
        else:
            rejected += 1
    return list(valid.values()), rejected


class LiveSources:
    def __init__(
        self, http: PublicHTTP, pubmed_email="", label_index: Path | None = None
    ):
        self.http = http
        self.email = pubmed_email
        self.label_index = label_index

    @staticmethod
    def _ingredient(item):
        return {
            "rxcui": str(item["rxcui"]),
            "name": clean_text(item["name"], 100),
            "tty": item["tty"],
        }

    def normalize(self, name):
        response = self.http.get(
            "RxNorm",
            f"{RX}/rxcui.json",
            {
                "name": name,
                "search": 1,
            },
        )
        ids = response.get("idGroup", {}).get("rxnormId") or []
        if not isinstance(ids, list):
            raise SourceError("RxNorm", "invalid_response")
        ids = list(dict.fromkeys(str(x) for x in ids if str(x).isdigit()))
        if len(ids) != 1:
            return {
                "input": name,
                "status": "ambiguous" if ids else "unresolved",
                "candidate_count": len(ids),
                "ingredients": [],
            }
        rxcui = ids[0]
        prop = (
            self.http.get("RxNorm", f"{RX}/rxcui/{rxcui}/properties.json").get(
                "properties"
            )
            or {}
        )
        if prop.get("tty") in {"IN", "PIN"} and prop.get("name"):
            ingredients = [self._ingredient({**prop, "rxcui": rxcui})]
            method = "ingredient_exact_normalized"
        else:
            # Do not silently guess among related ingredients or products.
            related = (
                self.http.get(
                    "RxNorm", f"{RX}/rxcui/{rxcui}/related.json", {"tty": "IN"}
                )
                .get("relatedGroup", {})
                .get("conceptGroup")
                or []
            )
            candidates = {}
            for group in related:
                for item in group.get("conceptProperties") or []:
                    if (
                        item.get("tty") == "IN"
                        and item.get("name")
                        and str(item.get("rxcui", "")).isdigit()
                    ):
                        candidates[str(item["rxcui"])] = self._ingredient(item)
            if len(candidates) != 1:
                return {
                    "input": name,
                    "status": "needs_ingredient_review",
                    "candidate_count": len(candidates),
                    "ingredients": [],
                }
            ingredients = list(candidates.values())
            method = "single_related_ingredient"
        return {
            "input": name,
            "status": "resolved",
            "method": method,
            "matched_rxcui": rxcui,
            "ingredients": ingredients,
        }

    def labels(self, ingredient):
        term = ingredient["name"].replace("\\", "").replace('"', "").upper()
        queries = [
            f'openfda.generic_name.exact:"{term}"',
            f'openfda.rxcui:"{ingredient["rxcui"]}"',
        ]
        for query in queries:
            result = self.http.get(
                "openFDA",
                FDA,
                {"search": query, "limit": 3},
                not_found_empty=True,
            )
            if not isinstance(result.get("results"), list):
                raise SourceError("openFDA", "invalid_response")
            refs = []
            for item in result["results"]:
                meta = item.get("openfda") or {}
                names = meta.get("generic_name") or []
                ids = {str(x) for x in meta.get("rxcui") or []}
                if (
                    ingredient["name"].casefold()
                    not in {str(x).casefold() for x in names}
                    and ingredient["rxcui"] not in ids
                ):
                    continue
                title = ", ".join(str(x) for x in names) or ingredient["name"]
                ref = reference(
                    "openFDA",
                    item.get("set_id"),
                    title + " — label record",
                    item.get("effective_time"),
                    origin="live_api",
                    interaction_section_present=bool(item.get("drug_interactions")),
                )
                if ref:
                    refs.append(ref)
            if refs:
                return refs
        return []

    def local_labels(self, ingredient):
        if not self.label_index:
            return []
        import json

        refs = []
        try:
            with self.label_index.open(encoding="utf-8") as file:
                for line in file:
                    item = json.loads(line)
                    if ingredient["rxcui"] not in item.get("rxcui", []):
                        continue
                    ref = reference(
                        "openFDA",
                        item.get("set_id"),
                        ", ".join(item.get("generic_names") or [ingredient["name"]])
                        + " — local label record",
                        item.get("effective_time"),
                        origin="local_audit_index",
                        interaction_section_present=item.get(
                            "interaction_present", False
                        ),
                        local_source_sha256=item.get("metadata_sha256", ""),
                    )
                    if ref:
                        refs.append(ref)
                    if len(refs) >= 5:
                        break
        except (OSError, ValueError) as exc:
            raise SourceError("Local label index", "unavailable") from exc
        return refs

    def literature(self, first, second):
        a = first["name"].replace('"', "")
        b = second["name"].replace('"', "")
        query = (
            f'"{a}"[Title/Abstract] AND "{b}"[Title/Abstract] '
            'AND ("drug interactions"[MeSH Terms] OR interaction[Title/Abstract])'
        )
        common = {"db": "pubmed", "retmode": "json", "tool": "medguard-research"}
        if self.email:
            common["email"] = self.email
        results = self.http.get(
            "PubMed",
            f"{PUBMED}/esearch.fcgi",
            {
                **common,
                "term": query,
                "retmax": 10,
                "sort": "relevance",
            },
        ).get("esearchresult")
        if not isinstance(results, dict):
            raise SourceError("PubMed", "invalid_response")
        ids = [str(x) for x in results.get("idlist", []) if str(x).isdigit()][:10]
        if not ids:
            return []
        summary = self.http.get(
            "PubMed", f"{PUBMED}/esummary.fcgi", {**common, "id": ",".join(ids)}
        ).get("result")
        if not isinstance(summary, dict):
            raise SourceError("PubMed", "invalid_response")
        refs = []
        for identifier in ids:
            item = summary.get(identifier) or {}
            ref = reference(
                "PubMed",
                identifier,
                item.get("title"),
                item.get("pubdate"),
                origin="live_api",
                journal=clean_text(item.get("fulljournalname"), 160),
                publication_types=[clean_text(x, 100) for x in item.get("pubtype", [])][
                    :8
                ],
            )
            if ref:
                refs.append(ref)
        return refs


class DemoSources:
    """Explicit synthetic fixture; no real medication names or source URLs."""

    names = {
        "research alpha": ("D001", "Research Alpha"),
        "research beta": ("D002", "Research Beta"),
        "research gamma": ("D003", "Research Gamma"),
    }

    def normalize(self, name):
        result = self.names.get(name.casefold())
        if not result:
            return {"input": name, "status": "unresolved", "ingredients": []}
        identifier, title = result
        return {
            "input": name,
            "status": "resolved",
            "method": "synthetic_fixture",
            "ingredients": [{"rxcui": identifier, "name": title, "tty": "DEMO"}],
        }

    def labels(self, ingredient):
        return [
            demo_ref(
                "label-" + ingredient["rxcui"].lower(),
                "Synthetic metadata record for " + ingredient["name"],
            )
        ]

    def local_labels(self, ingredient):
        return []

    def literature(self, first, second):
        identifier = "-".join(sorted([first["rxcui"], second["rxcui"]])).lower()
        return [
            demo_ref("study-" + identifier, "Synthetic bibliographic study record"),
            demo_ref("review-" + identifier, "Synthetic literature review record"),
        ]
