import { describe, expect, it } from "vitest";
import { SessionEventDedupe } from "./sessionEventDedupe";

describe("SessionEventDedupe (Task 60 offline)", () => {
  it("rejects duplicate operator keys", () => {
    const d = new SessionEventDedupe();
    const key = "11111111-1111-4111-8111-111111111111|operator_message|2026-11-13T20:00:00.000Z";
    expect(d.accept(key)).toBe(true);
    expect(d.accept(key)).toBe(false);
  });

  it("reset allows replay after reconnect lifecycle", () => {
    const d = new SessionEventDedupe();
    const key = "sess|operator_message|id-1";
    expect(d.accept(key)).toBe(true);
    d.reset();
    expect(d.accept(key)).toBe(true);
  });
});