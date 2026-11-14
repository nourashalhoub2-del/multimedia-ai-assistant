import { describe, expect, it } from "vitest";
import {
  LIVEKIT_SESSION_EVENT_SCHEMA_VERSION,
  parseSessionEvent,
  SESSION_EVENT_QUESTION_SUBMITTED,
} from "./sessionEvents";
import { SessionEventDedupe } from "./sessionEventDedupe";

const SESSION = "11111111-1111-4111-8111-111111111111";

function encode(obj: Record<string, unknown>): Uint8Array {
  return new TextEncoder().encode(JSON.stringify(obj));
}

describe("parseSessionEvent", () => {
  it("accepts valid question_submitted v1", () => {
    const payload = encode({
      schema_version: LIVEKIT_SESSION_EVENT_SCHEMA_VERSION,
      event: SESSION_EVENT_QUESTION_SUBMITTED,
      session_id: SESSION,
      language: "en",
      voice: false,
      ts: "2026-11-13T12:00:00.000Z",
    });
    const parsed = parseSessionEvent(payload, SESSION);
    expect(parsed?.event).toBe(SESSION_EVENT_QUESTION_SUBMITTED);
    expect(parsed?.sessionId).toBe(SESSION);
  });

  it("rejects wrong session id", () => {
    const payload = encode({
      schema_version: 1,
      event: SESSION_EVENT_QUESTION_SUBMITTED,
      session_id: "22222222-2222-4222-8222-222222222222",
      language: "en",
      voice: false,
      ts: "2026-11-13T12:00:00.000Z",
    });
    expect(parseSessionEvent(payload, SESSION)).toBeNull();
  });

  it("rejects malformed JSON", () => {
    expect(parseSessionEvent(new TextEncoder().encode("{"), SESSION)).toBeNull();
  });

  it("rejects unsupported schema version", () => {
    const payload = encode({
      schema_version: 99,
      event: SESSION_EVENT_QUESTION_SUBMITTED,
      session_id: SESSION,
      language: "en",
      voice: false,
      ts: "2026-11-13T12:00:00.000Z",
    });
    expect(parseSessionEvent(payload, SESSION)).toBeNull();
  });
});

describe("SessionEventDedupe", () => {
  it("drops duplicate keys", () => {
    const dedupe = new SessionEventDedupe();
    const key = `${SESSION}|question_submitted|2026-11-13T12:00:00.000Z`;
    expect(dedupe.accept(key)).toBe(true);
    expect(dedupe.accept(key)).toBe(false);
  });

  it("reset allows reuse after reconnect simulation", () => {
    const dedupe = new SessionEventDedupe();
    const key = "k";
    dedupe.accept(key);
    dedupe.reset();
    expect(dedupe.accept(key)).toBe(true);
  });
});
