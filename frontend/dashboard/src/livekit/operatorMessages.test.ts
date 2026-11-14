import { describe, expect, it } from "vitest";
import { buildOperatorMessage, parseOperatorMessage } from "./operatorMessages";

describe("buildOperatorMessage", () => {
  it("encodes operator payload with session id", () => {
    const bytes = buildOperatorMessage(
      "11111111-1111-4111-8111-111111111111",
      "Please step left",
      () => new Date("2026-11-13T20:00:00.000Z"),
    );
    expect(bytes).not.toBeNull();
    const json = JSON.parse(new TextDecoder().decode(bytes!));
    expect(json.event).toBe("operator_message");
    expect(json.session_id).toBe("11111111-1111-4111-8111-111111111111");
    expect(json.text).toBe("Please step left");
    expect(json.message_id).toMatch(
      /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i,
    );
    expect(json).not.toHaveProperty("access_token");
  });

  it("rejects empty text", () => {
    expect(buildOperatorMessage("11111111-1111-4111-8111-111111111111", "   ")).toBeNull();
  });
});
