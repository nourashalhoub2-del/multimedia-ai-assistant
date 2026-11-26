import type { BoundingBox, Observation } from "../api/client";

export const OVERLAY_VISIBLE_MS = 3_000;

export interface ArrivedObservation {
  observation: Observation;
  arrivedAtMs: number;
  expiresAtMs: number;
}

export interface Size {
  width: number;
  height: number;
}

export interface DisplayRect extends Size {
  left: number;
  top: number;
}

/** Rectangle occupied by an object-fit: contain video, excluding letterboxing. */
export function containedVideoRect(container: Size, video: Size): DisplayRect | null {
  if (container.width <= 0 || container.height <= 0 || video.width <= 0 || video.height <= 0) {
    return null;
  }
  const scale = Math.min(container.width / video.width, container.height / video.height);
  const width = video.width * scale;
  const height = video.height * scale;
  return {
    left: (container.width - width) / 2,
    top: (container.height - height) / 2,
    width,
    height,
  };
}

export function scaleBoundingBox(box: BoundingBox, videoRect: DisplayRect): DisplayRect {
  return {
    left: videoRect.left + box.x_min * videoRect.width,
    top: videoRect.top + box.y_min * videoRect.height,
    width: (box.x_max - box.x_min) * videoRect.width,
    height: (box.y_max - box.y_min) * videoRect.height,
  };
}

/** Receiving an old result cannot make its capture current again. */
export function receiveObservation(
  current: ArrivedObservation | null,
  observation: Observation | null,
  arrivedAtMs = Date.now(),
): ArrivedObservation | null {
  if (!observation) return null;
  const captured = Date.parse(observation.captured_at);
  if (!Number.isFinite(captured) || arrivedAtMs - captured > 15_000 || captured - arrivedAtMs > 5_000) return null;
  if (current?.observation.observation_id === observation.observation_id &&
      current.observation.captured_at === observation.captured_at) return current;
  return { observation, arrivedAtMs, expiresAtMs: Math.min(arrivedAtMs + OVERLAY_VISIBLE_MS, captured + 15_000) };
}

export function isFreshArrival(
  arrivedAtMs: number,
  nowMs = Date.now(),
  maxAgeMs = OVERLAY_VISIBLE_MS,
): boolean {
  return Number.isFinite(arrivedAtMs) && nowMs >= arrivedAtMs && nowMs - arrivedAtMs < maxAgeMs;
}
