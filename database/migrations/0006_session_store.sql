-- 0006_session_store.sql
-- Session-scoped frame metadata and Q&A history for SessionStore (derived JSON only;
-- no raw images). Complements visual_observations (search/pgvector) from 0004/0005.
-- Additive and idempotent. Requires 0001 (assistant_sessions FK).

BEGIN;

CREATE TABLE IF NOT EXISTS session_store_frames (
    frame_id      uuid        PRIMARY KEY,
    session_id    uuid        NOT NULL
        REFERENCES assistant_sessions (session_id) ON DELETE CASCADE,
    captured_at   timestamptz NOT NULL,
    evidence_json jsonb       NOT NULL,
    CONSTRAINT session_store_frames_evidence_nonempty CHECK (jsonb_typeof(evidence_json) = 'object')
);

CREATE INDEX IF NOT EXISTS session_store_frames_session_time_idx
    ON session_store_frames (session_id, captured_at DESC, frame_id DESC);

CREATE TABLE IF NOT EXISTS session_qa_records (
    answer_id    uuid        PRIMARY KEY,
    session_id   uuid        NOT NULL
        REFERENCES assistant_sessions (session_id) ON DELETE CASCADE,
    created_at   timestamptz NOT NULL,
    record_json  jsonb       NOT NULL,
    CONSTRAINT session_qa_records_json_nonempty CHECK (jsonb_typeof(record_json) = 'object')
);

CREATE INDEX IF NOT EXISTS session_qa_records_session_time_idx
    ON session_qa_records (session_id, created_at DESC, answer_id DESC);

INSERT INTO schema_migrations (version, description)
VALUES ('0006', 'session store frames and Q&A history')
ON CONFLICT (version) DO NOTHING;

COMMIT;
