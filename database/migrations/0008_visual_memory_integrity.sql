-- Preserve the complete derived evidence on refresh, including empty-step
-- provenance. No image bytes or media references are stored.
BEGIN;

ALTER TABLE visual_observations
    ADD COLUMN IF NOT EXISTS evidence_json jsonb NULL;

INSERT INTO schema_migrations (version, description)
VALUES ('0008', 'complete derived visual evidence for refresh parity')
ON CONFLICT (version) DO NOTHING;

COMMIT;
