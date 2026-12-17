"""Append-only SQL revisions for a separate corpus schema."""

from sqlalchemy import text

V1 = """
CREATE TABLE corpus.runs(
 rid text PRIMARY KEY, corpus_version text NOT NULL, manifest jsonb NOT NULL);
CREATE TABLE corpus.documents(doc text PRIMARY KEY, set_id text UNIQUE);
CREATE TABLE corpus.versions(
 vid text PRIMARY KEY, doc text NOT NULL REFERENCES corpus.documents,
 rid text NOT NULL REFERENCES corpus.runs, label text NOT NULL, revision text,
 effective text, content text NOT NULL, meta jsonb NOT NULL, url text NOT NULL,
 raw_path text NOT NULL, raw_sha text NOT NULL, ordinal int NOT NULL,
 retrieved timestamptz NOT NULL, active boolean NOT NULL);
CREATE UNIQUE INDEX one_current ON corpus.versions(doc) WHERE active;
CREATE TABLE corpus.passages(
 pid text PRIMARY KEY, vid text NOT NULL REFERENCES corpus.versions,
 section text NOT NULL, paragraph int NOT NULL, first_word int NOT NULL,
 last_word int NOT NULL, body text NOT NULL CHECK(length(body)>0),
 checksum text NOT NULL, active boolean NOT NULL,
 UNIQUE(vid,section,paragraph,first_word));
CREATE TABLE corpus.medications(rxcui text PRIMARY KEY, name text NOT NULL);
CREATE TABLE corpus.terms(term text, rxcui text REFERENCES corpus.medications,
 PRIMARY KEY(term,rxcui));
CREATE TABLE corpus.mentions(
 vid text REFERENCES corpus.versions, term text, status text NOT NULL,
 rxcui text REFERENCES corpus.medications, PRIMARY KEY(vid,term));
CREATE TABLE corpus.events(
 seq bigserial PRIMARY KEY,rid text REFERENCES corpus.runs,
 pid text REFERENCES corpus.passages, action text NOT NULL
 CHECK(action IN ('INDEX','REINDEX','DEACTIVATE')));
CREATE TABLE corpus.observations(
 rid text REFERENCES corpus.runs,vid text REFERENCES corpus.versions,
 state text NOT NULL, retired int NOT NULL, PRIMARY KEY(rid,vid));
CREATE TABLE corpus.errors(
 rid text REFERENCES corpus.runs, location text, reason text,
 PRIMARY KEY(rid,location));
"""


def migrate(engine):
    with engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(718632)"))
        c.execute(text("CREATE SCHEMA IF NOT EXISTS corpus"))
        c.execute(
            text(
                "CREATE TABLE IF NOT EXISTS corpus.migrations(revision int PRIMARY KEY)"
            )
        )
        for revision, sql in enumerate([V1], 1):
            if not c.scalar(
                text("SELECT 1 FROM corpus.migrations WHERE revision=:r"),
                dict(r=revision),
            ):
                for statement in sql.split(";"):
                    if statement.strip():
                        c.execute(text(statement))
                c.execute(
                    text("INSERT INTO corpus.migrations VALUES (:r)"), dict(r=revision)
                )
