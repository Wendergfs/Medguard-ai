"""PostgreSQL is opt-in for offline datawork only."""

import os

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def evidence_engine():
    value = os.getenv("DATABASE_URL")
    if not value:
        raise ValueError("Set DATABASE_URL for offline PostgreSQL import")
    url = make_url(value)
    if url.get_backend_name() != "postgresql":
        raise ValueError("Expected a PostgreSQL URL")
    return create_engine(url.set(drivername="postgresql+psycopg"), pool_pre_ping=True)
