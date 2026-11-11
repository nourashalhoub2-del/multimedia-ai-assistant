-- 0005_pgvector_embeddings.sql
-- PROPOSED. Optional pgvector extension and 512-d CLIP embedding column on
-- visual_observations (derived metadata only; no raw image bytes).
-- Requires 0004. Fails on hosts without the pgvector extension package installed.
-- Additive and idempotent only.

BEGIN;

CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE visual_observations
    ADD COLUMN IF NOT EXISTS clip_embedding vector(512) NULL;
ALTER TABLE visual_observations
    ADD COLUMN IF NOT EXISTS embedding_provider varchar(64) NULL;
ALTER TABLE visual_observations
    ADD COLUMN IF NOT EXISTS embedding_model_version varchar(128) NULL;

INSERT INTO schema_migrations (version, description)
VALUES ('0005', 'pgvector clip embeddings on visual_observations')
ON CONFLICT (version) DO NOTHING;

COMMIT;
