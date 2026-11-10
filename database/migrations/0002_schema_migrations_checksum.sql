-- 0002_schema_migrations_checksum.sql
-- PROPOSED (decision P2-A: plain versioned SQL migrations with checksums).
-- If P2-A is rejected before this file is applied anywhere, it can be removed.
--
-- Adds a nullable checksum column to the migration ledger, additively, without
-- editing 0001. The runner (backend/app/db/migrate.py) backfills checksums
-- (SHA-256 of LF-normalized file text) for rows where it is NULL, then refuses
-- to run if an applied file's checksum ever changes.

BEGIN;

ALTER TABLE schema_migrations ADD COLUMN IF NOT EXISTS checksum char(64) NULL;

INSERT INTO schema_migrations (version, description)
VALUES ('0002', 'record migration checksums')
ON CONFLICT (version) DO NOTHING;

COMMIT;
