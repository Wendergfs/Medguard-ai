-- Keep this schema aligned with app/models/evidence.py.
-- Existing deployments may have older VARCHAR(20) definitions that reject
-- FDA version values or UUID-shaped source record IDs.
BEGIN;

ALTER TABLE evidence_passages
    ALTER COLUMN source_record_id TYPE TEXT,
    ALTER COLUMN version TYPE TEXT;

COMMIT;
