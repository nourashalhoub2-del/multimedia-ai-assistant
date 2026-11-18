import type { BoundingBox, Observation } from "../api/client";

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

export function isFreshObservation(
  observation: Pick<Observation, "captured_at">,
  nowMs = Date.now(),
  maxAgeMs = 2_000,
): boolean {
  const capturedMs = Date.parse(observation.captured_at);
  return Number.isFinite(capturedMs) && capturedMs <= nowMs + 1_000 && nowMs - capturedMs <= maxAgeMs;
}
