/**
 * LiveKit session data events (Task 37). See docs/livekit-session-events.md
 */

export const LIVEKIT_SESSION_EVENT_SCHEMA_VERSION = 1;

export const SESSION_EVENT_QUESTION_SUBMITTED = "question_submitted" as const;

export type SessionEventName = typeof SESSION_EVENT_QUESTION_SUBMITTED;

export type SessionDataNotification = {
  schemaVersion: number;
  event: SessionEventName;
  sessionId: string;
  language: "en" | "ar";
  voice: boolean;
  ts: string;
  dedupeKey: string;
};

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function normalizeSessionId(id: string): string {
  return id.trim().toLowerCase();
}

/**
 * Parse and validate a data message. Returns null for malformed or wrong-session payloads.
 */
export function parseSessionEvent(
  payload: Uint8Array,
  expectedSessionId: string,
): SessionDataNotification | null {
  let text: string;
  try {
    text = new TextDecoder("utf-8", { fatal: true }).decode(payload);
  } catch {
    return null;
  }
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch {
    return null;
  }
  if (!isRecord(raw)) return null;
  const schemaVersion = raw.schema_version;
  if (schemaVersion !== LIVEKIT_SESSION_EVENT_SCHEMA_VERSION) return null;
  const event = raw.event;
  if (event !== SESSION_EVENT_QUESTION_SUBMITTED) return null;
  const sessionId = raw.session_id;
  if (typeof sessionId !== "string" || !UUID_RE.test(sessionId.trim())) return null;
  if (normalizeSessionId(sessionId) !== normalizeSessionId(expectedSessionId)) return null;
  const language = raw.language;
  if (language !== "en" && language !== "ar") return null;
  const voice = raw.voice;
  if (typeof voice !== "boolean") return null;
  const ts = raw.ts;
  if (typeof ts !== "string" || Number.isNaN(Date.parse(ts))) return null;
  const dedupeKey = `${normalizeSessionId(sessionId)}|${event}|${ts}`;
  return {
    schemaVersion: LIVEKIT_SESSION_EVENT_SCHEMA_VERSION,
    event: SESSION_EVENT_QUESTION_SUBMITTED,
    sessionId: normalizeSessionId(sessionId),
    language,
    voice,
    ts,
    dedupeKey,
  };
}
