import { describe, expect, it } from "vitest";
import { containedVideoRect, isFreshObservation, scaleBoundingBox } from "./detectionOverlay";

describe("live detection overlay geometry", () => {
  it("positions boxes inside a letterboxed video instead of the black bars", () => {
    const video = containedVideoRect(
      { width: 800, height: 600 },
      { width: 1920, height: 1080 },
    );
    expect(video).toEqual({ left: 0, top: 75, width: 800, height: 450 });
    const box = scaleBoundingBox(
      { x_min: 0.25, y_min: 0.2, x_max: 0.75, y_max: 0.8 },
      video!,
    );
    expect(box.left).toBe(200);
    expect(box.top).toBe(165);
    expect(box.width).toBe(400);
    expect(box.height).toBeCloseTo(270);
  });

  it("hides observations after two seconds", () => {
    const captured_at = "2026-11-18T12:00:00.000Z";
    const captured = Date.parse(captured_at);
    expect(isFreshObservation({ captured_at }, captured + 1_999)).toBe(true);
    expect(isFreshObservation({ captured_at }, captured + 2_001)).toBe(false);
  });
});
