import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app.core.util import canonical, utc_now


class QueueFull(RuntimeError):
    pass


class Conflict(RuntimeError):
    pass


class Store:
    def __init__(self, path: Path, limit=20):
        self.path = Path(path)
        self.limit = limit
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self):
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL CHECK(
                        status IN ('queued','running','completed','failed',
                                   'cancelled')),
                    mode TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    stage TEXT NOT NULL DEFAULT 'queued',
                    progress INTEGER NOT NULL DEFAULT 0,
                    names_json TEXT,
                    report_json TEXT,
                    error_code TEXT,
                    lease TEXT
                );
                CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, created_at);
                CREATE TABLE IF NOT EXISTS reviews (
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    reference_key TEXT NOT NULL,
                    decision TEXT NOT NULL CHECK(
                        decision IN ('unreviewed','include','exclude')),
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(job_id, reference_key)
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
                    event TEXT NOT NULL,
                    at TEXT NOT NULL
                );
            """)

    @staticmethod
    def event(conn, jid, event):
        conn.execute(
            "INSERT INTO events(job_id,event,at) VALUES (?,?,?)",
            (jid, event, utc_now()),
        )

    def enqueue(self, names, mode):
        jid = str(uuid4())
        now = utc_now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            count = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')"
            ).fetchone()[0]
            if count >= self.limit:
                raise QueueFull("Research queue is full.")
            conn.execute(
                """
                INSERT INTO jobs(id,status,mode,created_at,updated_at,names_json)
                VALUES(?,'queued',?,?,?,?)
            """,
                (jid, mode, now, now, canonical(names)),
            )
            self.event(conn, jid, "queued")
        return jid

    def claim(self, mode):
        cutoff = (datetime.now(UTC) - timedelta(minutes=30)).isoformat()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            stale = conn.execute(
                "SELECT id FROM jobs WHERE status='running' AND updated_at<?",
                (cutoff,),
            ).fetchall()
            for row in stale:
                conn.execute(
                    """
                    UPDATE jobs SET status='failed',stage='failed',
                        error_code='lease_expired',
                        names_json=NULL,lease=NULL,updated_at=? WHERE id=?
                """,
                    (utc_now(), row["id"]),
                )
                self.event(conn, row["id"], "lease_expired")
            row = conn.execute(
                """
                SELECT id,names_json FROM jobs WHERE status='queued' AND mode=?
                ORDER BY created_at,id LIMIT 1
            """,
                (mode,),
            ).fetchone()
            if not row:
                return None
            lease = str(uuid4())
            conn.execute(
                """
                UPDATE jobs SET status='running',stage='starting',lease=?,updated_at=?
                WHERE id=?
            """,
                (lease, utc_now(), row["id"]),
            )
            self.event(conn, row["id"], "started")
            return {
                "id": row["id"],
                "lease": lease,
                "names": json.loads(row["names_json"]),
            }

    def progress(self, jid, lease, stage, n, total):
        with self.connect() as conn:
            changed = conn.execute(
                """
                UPDATE jobs SET stage=?,progress=?,updated_at=?
                WHERE id=? AND lease=? AND status='running'
            """,
                (stage, min(95, int((n - 1) / total * 100)), utc_now(), jid, lease),
            )
            if changed.rowcount:
                self.event(conn, jid, "stage:" + stage)

    def finish(self, jid, lease, report=None):
        status = "completed" if report is not None else "failed"
        with self.connect() as conn:
            changed = conn.execute(
                """
                UPDATE jobs SET status=?,stage=?,progress=?,updated_at=?,
                    names_json=NULL,lease=NULL,report_json=?,error_code=?
                WHERE id=? AND lease=? AND status='running'
            """,
                (
                    status,
                    status,
                    100 if report is not None else 0,
                    utc_now(),
                    canonical(report) if report is not None else None,
                    None if report is not None else "research_failed",
                    jid,
                    lease,
                ),
            )
            if changed.rowcount:
                self.event(conn, jid, status)

    def list(self, limit=50, offset=0):
        with self.connect() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    """
                SELECT id,status,mode,created_at,updated_at,stage,progress,error_code
                FROM jobs ORDER BY created_at DESC,id LIMIT ? OFFSET ?
            """,
                    (limit, offset),
                ).fetchall()
            ]

    def metrics(self):
        with self.connect() as conn:
            counts = {
                row["status"]: row["n"]
                for row in conn.execute(
                    "SELECT status,COUNT(*) AS n FROM jobs GROUP BY status"
                )
            }
            return {
                status: counts.get(status, 0)
                for status in ("queued", "running", "completed", "failed", "cancelled")
            }

    def get(self, jid):
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT id,status,mode,created_at,updated_at,stage,progress,
                       report_json,error_code
                FROM jobs WHERE id=?
            """,
                (jid,),
            ).fetchone()
            if row is None:
                raise KeyError(jid)
            result = dict(row)
            result["report"] = json.loads(result.pop("report_json") or "null")
            result["reviews"] = {
                r["reference_key"]: {
                    "decision": r["decision"],
                    "updated_at": r["updated_at"],
                }
                for r in conn.execute("SELECT * FROM reviews WHERE job_id=?", (jid,))
            }
            result["events"] = [
                dict(r)
                for r in conn.execute(
                    "SELECT event,at FROM events WHERE job_id=? ORDER BY id", (jid,)
                )
            ]
            return result

    def review(self, jid, key, decision):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT status,report_json FROM jobs WHERE id=?", (jid,)
            ).fetchone()
            if row is None:
                raise KeyError(jid)
            if row["status"] != "completed":
                raise Conflict("Research job is not completed.")
            if key not in {
                r["key"] for r in json.loads(row["report_json"])["references"]
            }:
                raise Conflict("Reference not present in the report.")
            conn.execute(
                """
                INSERT INTO reviews(job_id,reference_key,decision,updated_at)
                VALUES(?,?,?,?)
                ON CONFLICT(job_id,reference_key) DO UPDATE SET
                    decision=excluded.decision,updated_at=excluded.updated_at
            """,
                (jid, key, decision, utc_now()),
            )
            self.event(conn, jid, "reference_reviewed")

    def cancel(self, jid):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None:
                raise KeyError(jid)
            if row["status"] != "queued":
                raise Conflict("Only queued jobs can be cancelled.")
            conn.execute(
                """
                UPDATE jobs SET status='cancelled',stage='cancelled',names_json=NULL,
                    updated_at=? WHERE id=?
            """,
                (utc_now(), jid),
            )
            self.event(conn, jid, "cancelled")

    def delete(self, jid):
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT status FROM jobs WHERE id=?", (jid,)).fetchone()
            if row is None:
                raise KeyError(jid)
            if row["status"] == "running":
                raise Conflict("A running job cannot be deleted.")
            conn.execute("DELETE FROM jobs WHERE id=?", (jid,))
