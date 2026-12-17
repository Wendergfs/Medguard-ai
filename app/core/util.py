import hashlib
import html
import json
from datetime import UTC, datetime


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def clean_text(value, limit=500):
    return " ".join(html.unescape(str(value or "")).split())[:limit]
