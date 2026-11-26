import { describe, expect, it } from "vitest";
import {
  containedVideoRect,
  isFreshArrival,
  receiveObservation,
  scaleBoundingBox,
} from "./detectionOverlay";
import type { Observation } from "../api/client";

describe("live detection overlay geometry", () => {
  it("uses the portrait video aspect ratio", () => {
    const rect = containedVideoRect({ width: 800, height: 600 }, { width: 720, height: 960 });
    expect(rect).toEqual({ left: 175, top: 0, width: 450, height: 600 });
    expect(scaleBoundingBox({ x_min: 0.2, y_min: 0.25, x_max: 0.8, y_max: 0.75 }, rect!).left).toBe(265);
  });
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

  it("shows a delayed observation for three seconds after arrival, not capture", () => {
    const observation = {
      observation_id: "late-frame",
      captured_at: "2026-11-18T12:00:00.000Z",
      detections: [],
      ocr_lines: [],
      quality_score: null,
      quality_issues: [],
      detection: null,
      ocr: null,
    } satisfies Observation;
    const arrival = Date.parse("2026-11-18T12:00:09.000Z");
    const received = receiveObservation(null, observation, arrival)!;

    expect(received.observation.observation_id).toBe("late-frame");
    expect(isFreshArrival(received.arrivedAtMs, arrival + 2_999)).toBe(true);
    expect(isFreshArrival(received.arrivedAtMs, arrival + 3_000)).toBe(false);
    expect(isFreshArrival(received.arrivedAtMs, arrival + 3_001)).toBe(false);
    const nearExpiry = receiveObservation(null, observation, arrival + 5_000)!;
    expect(nearExpiry.expiresAtMs).toBe(Date.parse(observation.captured_at) + 15_000);
  });

  it("does not extend visibility when polling returns the same observation", () => {
    const observation = {
      observation_id: "same-frame",
      captured_at: new Date(1_000).toISOString(),
      detections: [],
      ocr_lines: [],
      quality_score: null,
      quality_issues: [],
      detection: null,
      ocr: null,
    } satisfies Observation;
    const first = receiveObservation(null, observation, 1_000)!;
    expect(receiveObservation(first, observation, 2_000)).toBe(first);
    expect(receiveObservation(first, null, 2_000)).toBeNull();
    expect(receiveObservation(first, observation, 16_001)).toBeNull();
    const refreshed = { ...observation, captured_at: new Date(2_000).toISOString() };
    expect(receiveObservation(first, refreshed, 2_000)?.arrivedAtMs).toBe(2_000);
  });
});
