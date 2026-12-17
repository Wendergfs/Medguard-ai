import httpx

from app.core.util import clean_text
from app.models.rxnorm import RxNormCandidate, RxNormSearchResponse
from app.tools.http import PublicHTTP, SourceError

RXNORM_BASE_URL = "https://rxnav.nlm.nih.gov/REST"


class RxNormServiceError(Exception):
    """Raised when RxNorm cannot provide a usable response."""


async def search_rxnorm_medications(
    term: str,
    max_entries: int = 10,
    client: httpx.AsyncClient | None = None,
) -> RxNormSearchResponse:
    """Search medication concepts using the official RxNorm API."""

    normalized_term = term.strip()
    if not normalized_term:
        raise ValueError("Medication search term must not be empty.")

    if not 1 <= max_entries <= 20:
        raise ValueError("max_entries must be between 1 and 20.")

    params: dict[str, str | int] = {
        "term": normalized_term,
        "maxEntries": max_entries,
        "option": 1,
    }
    owns_client = client is None

    try:
        if owns_client:
            client = httpx.AsyncClient(
                base_url=RXNORM_BASE_URL,
                timeout=10.0,
            )

        assert client is not None
        response = await client.get(
            "/approximateTerm.json",
            params=params,
        )
        response.raise_for_status()
        payload = response.json()

    except httpx.TimeoutException as exc:
        raise RxNormServiceError("RxNorm request timed out.") from exc
    except httpx.HTTPError as exc:
        raise RxNormServiceError("RxNorm request failed.") from exc
    except ValueError as exc:
        raise RxNormServiceError("RxNorm returned an invalid response.") from exc
    finally:
        if owns_client and client is not None:
            await client.aclose()

    try:
        return _parse_candidates(payload, normalized_term)
    except (AttributeError, TypeError, ValueError, OverflowError) as exc:
        raise RxNormServiceError("Invalid candidate data.") from exc


def _parse_candidates(payload, normalized_term: str) -> RxNormSearchResponse:
    group = payload.get("approximateGroup") or {}
    raw_candidates = group.get("candidate") or []

    if isinstance(raw_candidates, dict):
        raw_candidates = [raw_candidates]

    if not isinstance(raw_candidates, list):
        raise ValueError("Invalid candidate list")
    candidates = [
        RxNormCandidate(
            rxcui=item["rxcui"],
            name=item.get("name"),
            score=(float(item["score"]) if item.get("score") is not None else None),
            rank=(int(item["rank"]) if item.get("rank") is not None else None),
            source=item.get("source"),
        )
        for item in raw_candidates
        if isinstance(item, dict) and item.get("rxcui")
    ]

    return RxNormSearchResponse(
        query=normalized_term,
        candidates=candidates,
    )


class RxNormService:
    def __init__(self, http: PublicHTTP):
        self.http = http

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
            f"{RXNORM_BASE_URL}/rxcui.json",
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
            self.http.get(
                "RxNorm", f"{RXNORM_BASE_URL}/rxcui/{rxcui}/properties.json"
            ).get("properties")
            or {}
        )
        if prop.get("tty") in {"IN", "PIN"} and prop.get("name"):
            ingredients = [self._ingredient({**prop, "rxcui": rxcui})]
            method = "ingredient_exact_normalized"
        else:
            # Do not silently guess among related ingredients or products.
            related = (
                self.http.get(
                    "RxNorm",
                    f"{RXNORM_BASE_URL}/rxcui/{rxcui}/related.json",
                    {"tty": "IN"},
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
