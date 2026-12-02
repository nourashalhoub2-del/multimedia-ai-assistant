-- 0004_visual_memory.sql
-- PROPOSED. Session-scoped visual memory: DERIVED evidence only (object labels,
-- OCR text, boxes, confidences, provenance). No images, frames, audio, video
-- or embeddings of faces are stored. Raw frames are never persisted.
--
-- Retention: every row cascades from assistant_sessions, so purging a session
-- (retention R1-R5, pending approval) deletes its visual memory. purge_after on
-- observations allows earlier, finer-grained expiry.
-- Embeddings (pgvector) are deliberately NOT here: they need CREATE EXTENSION
-- (approval) and live in a later migration.
-- Additive and idempotent only. Requires 0001.

BEGIN;

CREATE TABLE IF NOT EXISTS visual_observations (
    observation_id    uuid        PRIMARY KEY,  -- = frame_id (idempotent writes)
    session_id        uuid        NOT NULL
        REFERENCES assistant_sessions (session_id) ON DELETE CASCADE,
    captured_at       timestamptz NOT NULL,
    recorded_at       timestamptz NOT NULL,
    purge_after       timestamptz NOT NULL,
    pipeline_version  varchar(64) NOT NULL,
    processed_width   integer     NOT NULL,
    processed_height  integer     NOT NULL,
    detection_status  varchar(16) NOT NULL,
    ocr_status        varchar(16) NOT NULL,
    CONSTRAINT visual_observations_dimensions_positive CHECK (processed_width > 0 AND processed_height > 0),
    CONSTRAINT visual_observations_detection_status CHECK (detection_status IN ('ok', 'unavailable', 'failed')),
    CONSTRAINT visual_observations_ocr_status CHECK (ocr_status IN ('ok', 'unavailable', 'failed')),
    CONSTRAINT visual_observations_purge_after_recorded CHECK (purge_after >= recorded_at)
);

CREATE INDEX IF NOT EXISTS visual_observations_session_time_idx
    ON visual_observations (session_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS visual_observations_purge_after_idx
    ON visual_observations (purge_after);

CREATE TABLE IF NOT EXISTS observation_detections (
    detection_id   uuid        PRIMARY KEY,
    observation_id uuid        NOT NULL
        REFERENCES visual_observations (observation_id) ON DELETE CASCADE,
    session_id     uuid        NOT NULL,  -- denormalised for session-scoped search
    label          varchar(64) NOT NULL,
    confidence     real        NOT NULL,
    x_min real NOT NULL, y_min real NOT NULL, x_max real NOT NULL, y_max real NOT NULL,
    provider       varchar(64) NOT NULL,
    model_version  varchar(128) NULL,
    CONSTRAINT observation_detections_confidence_range CHECK (confidence >= 0 AND confidence <= 1),
    CONSTRAINT observation_detections_box CHECK (
        x_min >= 0 AND y_min >= 0 AND x_max <= 1 AND y_max <= 1 AND x_min < x_max AND y_min < y_max
    ),
    CONSTRAINT observation_detections_label_nonempty CHECK (length(label) >= 1)
);

CREATE INDEX IF NOT EXISTS observation_detections_session_label_idx
    ON observation_detections (session_id, label);

CREATE TABLE IF NOT EXISTS observation_ocr_lines (
    ocr_line_id    uuid         PRIMARY KEY,
    observation_id uuid         NOT NULL
        REFERENCES visual_observations (observation_id) ON DELETE CASCADE,
    session_id     uuid         NOT NULL,
    line_text      varchar(300) NOT NULL,
    text_language  varchar(8)   NULL,
    confidence     real         NOT NULL,
    x_min real NOT NULL, y_min real NOT NULL, x_max real NOT NULL, y_max real NOT NULL,
    provider       varchar(64)  NOT NULL,
    model_version  varchar(128) NULL,
    CONSTRAINT observation_ocr_confidence_range CHECK (confidence >= 0 AND confidence <= 1),
    CONSTRAINT observation_ocr_box CHECK (
        x_min >= 0 AND y_min >= 0 AND x_max <= 1 AND y_max <= 1 AND x_min < x_max AND y_min < y_max
    ),
    CONSTRAINT observation_ocr_text_nonempty CHECK (length(line_text) >= 1)
);

CREATE INDEX IF NOT EXISTS observation_ocr_lines_session_idx
    ON observation_ocr_lines (session_id);

INSERT INTO schema_migrations (version, description)
VALUES ('0004', 'session-scoped visual memory (derived evidence only)')
ON CONFLICT (version) DO NOTHING;

COMMIT;
