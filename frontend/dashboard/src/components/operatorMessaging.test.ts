import { describe, expect, it } from "vitest";
import { OPERATOR_MESSAGE_PLACEHOLDER } from "./operatorMessaging";

describe("operator message placeholder", () => {
  it("uses the approved neutral example", () => {
    expect(OPERATOR_MESSAGE_PLACEHOLDER).toBe("e.g. Hello, I can see your camera now.");
  });

  it("contains no movement or direction words", () => {
    const forbidden = /\b(move|left|right|forward|backward|ahead|behind|turn|step|walk|up|down)\b/i;
    expect(OPERATOR_MESSAGE_PLACEHOLDER).not.toMatch(forbidden);
  });
});
