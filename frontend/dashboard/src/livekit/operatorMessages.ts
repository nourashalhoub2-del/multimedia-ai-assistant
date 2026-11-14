/**
 * Operator → mobile data messages (Task 51 draft). See docs/livekit-session-events.md.
 * Not sent unless LiveKit room is connected with an operator grant.
 */

export const OPERATOR_MESSAGE_SCHEMA_VERSION = 1 as const;

export type OperatorToMobilePayload = {
  schema_version: typeof OPERATOR_MESSAGE_SCHEMA_VERSION;
  event: "operator_message";
  session_id: string;
  text: string;
  ts: string;
  /** Stable id for dedupe when LiveKit replays the same payload (publisher SHOULD set). */
  message_id?: string;
};

const MAX_TEXT = 500;

const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export type ParsedOperatorMessage = {
  sessionId: string;
  text: string;
  timestamp: string;
  dedupeKey: string;
};

/** Parse inbound operator payloads (symmetry tests / future mobile echo). */
export function parseOperatorMessage(
  payload: Uint8Array,
  expectedSessionId: string,
  now: Date = new Date(),
  maxAgeMs = 10 * 60 * 1000,
): ParsedOperatorMessage | null {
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
  if (typeof raw !== "object" || raw === null) return null;
  const o = raw as Record<string, unknown>;
  if (o.schema_version !== OPERATOR_MESSAGE_SCHEMA_VERSION) return null;
  if (o.event !== "operator_message") return null;
  const sessionId = o.session_id;
  if (typeof sessionId !== "string" || !UUID_RE.test(sessionId.trim())) return null;
  if (sessionId.trim().toLowerCase() !== expectedSessionId.trim().toLowerCase()) return null;
  const body = o.text;
  if (typeof body !== "string" || !body.trim() || body.length > MAX_TEXT) return null;
  const ts = o.ts;
  if (typeof ts !== "string" || Number.isNaN(Date.parse(ts))) return null;
  const age = now.getTime() - Date.parse(ts);
  if (age < 0 || age > maxAgeMs) return null;
  const messageId = o.message_id;
  if (messageId !== undefined) {
    if (typeof messageId !== "string" || !UUID_RE.test(messageId.trim())) return null;
  }
  const norm = sessionId.trim().toLowerCase();
  const dedupeKey =
    messageId !== undefined
      ? `${norm}|operator_message|${messageId.trim().toLowerCase()}`
      : `${norm}|operator_message|${ts}`;
  return {
    sessionId: norm,
    text: body.trim(),
    timestamp: ts,
    dedupeKey,
  };
}

export function buildOperatorMessage(sessionId: string, text: string, now: () => Date = () => new Date()): Uint8Array | null {
  const trimmed = text.trim();
  if (!trimmed || trimmed.length > MAX_TEXT) return null;
  const payload: OperatorToMobilePayload = {
    schema_version: OPERATOR_MESSAGE_SCHEMA_VERSION,
    event: "operator_message",
    session_id: sessionId.trim().toLowerCase(),
    text: trimmed,
    ts: now().toISOString(),
    message_id: crypto.randomUUID(),
  };
  return new TextEncoder().encode(JSON.stringify(payload));
}
