"""Resolve which evidence source the API should use at runtime."""

from __future__ import annotations

import os
from functools import lru_cache

from app.core.database import SessionLocal, database_available


@lru_cache(maxsize=1)
def active_data_source() -> str:
    """Return ``"database"`` or ``"demo"``.

    ``MEDGUARD_DATA_SOURCE`` may force a choice (``database`` or ``demo``).
    The default ``auto`` uses PostgreSQL only when it is reachable; otherwise
    the bundled synthetic fixture keeps the application fully functional.
    """
    configured = os.getenv("MEDGUARD_DATA_SOURCE", "auto").strip().casefold()
    if configured == "database":
        return "database"
    if configured == "demo":
        return "demo"
    return "database" if SessionLocal and database_available() else "demo"


def data_source_status() -> dict:
    return {
        "active": active_data_source(),
        "database_configured": bool(os.getenv("DATABASE_URL")),
        "database_reachable": database_available(),
    }
