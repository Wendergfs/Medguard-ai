"""Bounded public-source requests with per-workflow caching and pacing."""

import threading
import time
from collections import OrderedDict
from copy import deepcopy

import httpx


class SourceError(RuntimeError):
    def __init__(self, source: str, reason: str):
        self.source = source
        self.reason = reason
        super().__init__(f"{source}: {reason}")


class PublicHTTP:
    def __init__(self, timeout=10.0, ttl=900, transport=None):
        self.client = httpx.Client(
            timeout=timeout,
            follow_redirects=False,
            transport=transport,
            headers={
                "Accept": "application/json",
                "User-Agent": "MedGuardAI-Research/3.0",
            },
        )
        self.ttl = ttl
        self.cache = OrderedDict()
        self.lock = threading.Lock()
        self.last = {}

    def close(self):
        self.client.close()

    def get(self, source, url, params=None, not_found_empty=False):
        params = params or {}
        key = (source, url, tuple(sorted(params.items())))
        with self.lock:
            now = time.monotonic()
            if key in self.cache:
                expiry, result = self.cache[key]
                if expiry > now:
                    self.cache.move_to_end(key)
                    return deepcopy(result)
                del self.cache[key]
            delay = 0.4 - (now - self.last.get(source, 0))
            if delay > 0:
                time.sleep(delay)
            self.last[source] = time.monotonic()
            try:
                result = self.client.get(url, params=params)
                if result.status_code == 404 and not_found_empty:
                    failure = result.json().get("error") or {}
                    if failure.get("code") != "NOT_FOUND":
                        raise SourceError(source, "unavailable")
                    data = {"results": []}
                else:
                    if result.status_code == 429:
                        raise SourceError(source, "rate_limited")
                    result.raise_for_status()
                    data = result.json()
                if not isinstance(data, dict):
                    raise SourceError(source, "invalid_response")
                if source == "openFDA" and isinstance(data.get("results"), list):
                    # Only retain metadata and section presence in the cache.
                    data = {
                        "results": [
                            {
                                "set_id": item.get("set_id"),
                                "effective_time": item.get("effective_time"),
                                "openfda": {
                                    key: (item.get("openfda") or {}).get(key, [])
                                    for key in ("generic_name", "rxcui")
                                },
                                "drug_interactions": bool(
                                    item.get("drug_interactions")
                                ),
                            }
                            for item in data["results"]
                            if isinstance(item, dict)
                        ]
                    }
            except (httpx.HTTPError, ValueError) as exc:
                raise SourceError(source, "unavailable") from exc
            if self.ttl:
                self.cache[key] = (time.monotonic() + self.ttl, deepcopy(data))
                while len(self.cache) > 256:
                    self.cache.popitem(last=False)
            return data
