-- 0003_session_room_generation.sql
-- PROPOSED (docs/livekit-room-generation-design.md; decision D21).
--
-- Persists the LiveKit consent generation of each session. Every media-consent
-- withdrawal increments it and moves the session to room assist-{id}-g{n}, so
-- LiveKit tokens issued for an earlier room can never join the current one.
-- Additive only: existing rows get generation 0 (room name assist-{id}, unchanged).

BEGIN;

ALTER TABLE assistant_sessions ADD COLUMN IF NOT EXISTS room_generation integer NOT NULL DEFAULT 0 CHECK (room_generation >= 0);

INSERT INTO schema_migrations (version, description)
VALUES ('0003', 'session LiveKit room consent generation')
ON CONFLICT (version) DO NOTHING;

COMMIT;
