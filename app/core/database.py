"""Database engine setup.

A missing ``DATABASE_URL`` no longer prevents the API from starting: the
application falls back to the bundled offline demo fixture so the full stack
(workflow, RAG, tools, benchmarking, web UI) is usable without PostgreSQL.
"""

import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

engine = (
    create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 2},
    )
    if DATABASE_URL
    else None
)

SessionLocal = (
    sessionmaker(autocommit=False, autoflush=False, bind=engine) if engine else None
)

Base = declarative_base()


def database_available() -> bool:
    """Return whether PostgreSQL can actually be reached."""
    if engine is None:
        return False
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def test_connection():
    if engine is None:
        print("DATABASE_URL is not configured; the demo data source is active.")
        return
    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT version();"))
            print("PostgreSQL connection successful!")
            print(result.scalar())
    except Exception as error:
        print("Database connection failed:")
        print(error)


if __name__ == "__main__":
    test_connection()
