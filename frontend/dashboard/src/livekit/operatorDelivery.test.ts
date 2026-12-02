import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AlertIcon } from "../components/console/AlertIcon";
import { AlertsPanel } from "../components/AlertsPanel";
import { VIEWER_ROOM_OPTIONS } from "../components/LiveStreamPanel";
import {
  buildOperatorMessageWithId,
  MAX_CLOCK_SKEW_MS,
  parseOperatorAck,
  parseOperatorMessage,
} from "./operatorMessages";

const fixtures = JSON.parse(
  readFileSync(
    join(dirname(fileURLToPath(import.meta.url)), "../../../../tests/fixtures/livekit_data_contract.json"),
    "utf-8",
  ),
) as Record<string, Record<string, unknown>>;

const SESSION = "11111111-1111-4111-8111-111111111111";
const encode = (value: unknown) => new TextEncoder().encode(JSON.stringify(value));

describe("helper message delivery receipt", () => {
  it("the sent payload carries the id the phone will acknowledge", () => {
    const built = buildOperatorMessageWithId(SESSION, "Turn around", () => new Date("2026-12-01T12:00:00Z"));
    expect(built).not.toBeNull();
    const parsed = JSON.parse(new TextDecoder().decode(built!.payload));
    expect(parsed.message_id).toBe(built!.messageId);
    expect(parsed.text).toBe("Turn around");
  });

  it("accepts the phone's receipt from the shared contract (ids only)", () => {
    const ack = fixtures.operator_message_ack_valid;
    expect(ack).not.toHaveProperty("text");
    expect(parseOperatorAck(encode(ack), SESSION)).toBe("33333333-3333-4333-8333-333333333333");
  });

  it("ignores receipts for another session, bad ids and other events", () => {
    const ack = fixtures.operator_message_ack_valid;
    expect(parseOperatorAck(encode(ack), "22222222-2222-4222-8222-222222222222")).toBeNull();
    expect(parseOperatorAck(encode({ ...ack, message_id: "nope" }), SESSION)).toBeNull();
    expect(parseOperatorAck(encode(fixtures.operator_message_valid), SESSION)).toBeNull();
    expect(parseOperatorAck(new TextEncoder().encode("{not json"), SESSION)).toBeNull();
  });

  it("tolerates a few minutes of clock difference between laptop and phone", () => {
    const now = new Date("2026-12-01T12:00:00Z");
    const ahead = (ms: number) => encode({
      schema_version: 1, event: "operator_message", session_id: SESSION, text: "Hi",
      ts: new Date(now.getTime() + ms).toISOString(),
    });
    expect(parseOperatorMessage(ahead(2_000), SESSION, now)).not.toBeNull();
    expect(parseOperatorMessage(ahead(MAX_CLOCK_SKEW_MS + 60_000), SESSION, now)).toBeNull();
  });
});

describe("warning card icons", () => {
  it("are inline SVG, never a font glyph", () => {
    const markup = renderToStaticMarkup(createElement(AlertIcon, { type: "wall" }));
    expect(markup).toMatch(/^<svg[^>]*viewBox="0 0 24 24"/);
    expect(markup).toContain('stroke="currentColor"');
    expect(markup).toContain('aria-hidden="true"');
    expect(markup).toContain("<path");
  });

  it("every warning card has an SVG icon", () => {
    const types = ["wall", "closed_door", "camera_blocked", "sign", "proximity", "new_object", "new_text", "scene_change"] as const;
    const alerts = types.map((alert_type, i) => ({
      event_id: String(i), seq: i + 1, session_id: "s", timestamp: "2026-12-01T12:00:00Z", alert_type,
      message: alert_type, frame_id: "f", confidence: 0.9, announce: true,
    }));
    const markup = renderToStaticMarkup(createElement(AlertsPanel, { alerts }));
    expect(markup.match(/<svg /g)).toHaveLength(types.length);
    expect(markup).not.toMatch(/[🚪🪧▮◼●＋↻]/u);
  });
});

describe("live video quality", () => {
  it("never lets the dashboard ask the phone for a smaller picture", () => {
    expect(VIEWER_ROOM_OPTIONS).toEqual({ adaptiveStream: false, dynacast: false });
  });
});
