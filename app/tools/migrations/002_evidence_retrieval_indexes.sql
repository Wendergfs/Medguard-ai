-- Support exact normalized medication-term lookup and lexical evidence search.
CREATE INDEX IF NOT EXISTS ix_medication_terms_normalized_name
    ON medication_terms (lower(btrim(name)));

CREATE INDEX IF NOT EXISTS ix_evidence_passages_source_text_fts
    ON evidence_passages
    USING GIN (to_tsvector('english', source_text));
