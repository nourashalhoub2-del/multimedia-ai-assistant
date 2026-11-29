-- Opt-in anonymized still images only; broad media persistence remains forbidden.
BEGIN;

ALTER TABLE session_consent_records
    ADD COLUMN IF NOT EXISTS image_storage boolean NOT NULL DEFAULT false;
ALTER TABLE visual_observations
    ADD COLUMN IF NOT EXISTS anonymized_jpeg bytea NULL;
ALTER TABLE visual_observations
    ADD COLUMN IF NOT EXISTS image_storage_blocked boolean NOT NULL DEFAULT false;

INSERT INTO schema_migrations (version, description)
VALUES ('0009', 'revocable private anonymized observation images')
ON CONFLICT (version) DO NOTHING;

COMMIT;
