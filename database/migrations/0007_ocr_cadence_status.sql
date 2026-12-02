BEGIN;

-- The existing status constraint remains unchanged for compatibility. This
-- additive flag lets persistence reconstruct the API-level `skipped` state.
ALTER TABLE visual_observations
    ADD COLUMN IF NOT EXISTS ocr_cadence_skipped boolean NOT NULL DEFAULT false;

INSERT INTO schema_migrations (version, description)
VALUES ('0007', 'distinguish OCR cadence skips from unavailable providers')
ON CONFLICT (version) DO NOTHING;

COMMIT;
