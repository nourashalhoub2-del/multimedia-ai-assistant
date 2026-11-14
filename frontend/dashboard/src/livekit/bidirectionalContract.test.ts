import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { buildOperatorMessage, parseOperatorMessage } from "./operatorMessages";
import { parseSessionEvent } from "./sessionEvents";

const fixtures = JSON.parse(
  readFileSync(
    join(dirname(fileURLToPath(import.meta.url)), "../../../../tests/fixtures/livekit_data_contract.json"),
    "utf-8",
  ),
) as Record<string, Record<string, unknown>>;

const SESSION = "11111111-1111-4111-8111-111111111111";

describe("bidirectional LiveKit data contract (Task 52)", () => {
  it("operator build/parse round-trip", () => {
    const bytes = buildOperatorMessage(SESSION, "Please move slightly left", () => new Date("2026-11-13T20:00:01.000Z"));
    expect(bytes).not.toBeNull();
    const parsed = parseOperatorMessage(bytes!, SESSION, new Date("2026-11-13T20:00:05.000Z"));
    expect(parsed?.text).toBe("Please move slightly left");
  });

  it("rejects wrong session", () => {
    const raw = fixtures.operator_message_wrong_session;
    const bytes = new TextEncoder().encode(JSON.stringify(raw));
    expect(parseOperatorMessage(bytes, SESSION)).toBeNull();
  });

  it("question_submitted fixture matches dashboard parser", () => {
    const raw = fixtures.question_submitted_valid;
    const bytes = new TextEncoder().encode(JSON.stringify(raw));
    const parsed = parseSessionEvent(bytes, SESSION);
    expect(parsed?.event).toBe("question_submitted");
    expect(parsed?.voice).toBe(false);
  });

  it("rejects unsupported schema version", () => {
    const bytes = new TextEncoder().encode(JSON.stringify(fixtures.operator_message_bad_schema));
    expect(parseOperatorMessage(bytes, SESSION, new Date("2026-11-13T20:00:05.000Z"))).toBeNull();
  });

  it("rejects stale timestamps", () => {
    const bytes = new TextEncoder().encode(JSON.stringify(fixtures.operator_message_stale_ts));
    expect(parseOperatorMessage(bytes, SESSION, new Date("2026-11-13T20:00:05.000Z"))).toBeNull();
  });

  it("rejects oversized text", () => {
    const oversized = {
      ...fixtures.operator_message_valid,
      text: "x".repeat(501),
    };
    const bytes = new TextEncoder().encode(JSON.stringify(oversized));
    expect(buildOperatorMessage(SESSION, "x".repeat(501))).toBeNull();
    expect(parseOperatorMessage(bytes, SESSION, new Date("2026-11-13T20:00:05.000Z"))).toBeNull();
  });

  it("message_id yields stable dedupe distinct from ts-only", () => {
    const raw = fixtures.operator_message_with_message_id;
    const bytes = new TextEncoder().encode(JSON.stringify(raw));
    const parsed = parseOperatorMessage(bytes, SESSION, new Date("2026-11-13T20:00:05.000Z"));
    expect(parsed?.dedupeKey).toContain("33333333-3333-4333-8333-333333333333");
  });

  it("stable dedupe key for duplicate events", () => {
    const raw = fixtures.operator_message_duplicate_pair;
    const bytes = new TextEncoder().encode(JSON.stringify(raw));
    const now = new Date("2026-11-13T20:00:15.000Z");
    const a = parseOperatorMessage(bytes, SESSION, now);
    const b = parseOperatorMessage(bytes, SESSION, now);
    expect(a?.dedupeKey).toBe(b?.dedupeKey);
  });
});
