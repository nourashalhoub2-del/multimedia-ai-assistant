/**
 * Task 32 — shared helpers for frames / Q&A panels (no React).
 */
import type { EvidenceRef, FramePreview, HistoryItem } from "../api/client";

/** Team guide: polling must not run faster than once every 5 seconds. */
export const MIN_SESSION_POLL_MS = 5_000;
export const DEFAULT_SESSION_POLL_MS = 15_000;

export function assertPollIntervalMs(intervalMs: number): number {
  if (!Number.isFinite(intervalMs) || intervalMs < MIN_SESSION_POLL_MS) {
    return MIN_SESSION_POLL_MS;
  }
  return Math.trunc(intervalMs);
}

export function assertMatchingSessionId(pageSessionId: string, expectedSessionId: string): void {
  if (pageSessionId.trim().toLowerCase() !== expectedSessionId.trim().toLowerCase()) {
    throw new Error("session_id mismatch");
  }
}

export function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

export function formatDetectionPreview(labels: string[]): string {
  return labels.length ? labels.join(", ") : "none detected";
}

export function formatOcrPreview(snippets: string[]): string {
  return snippets.length ? snippets.map((t) => `"${t}"`).join(", ") : "none read";
}

export function formatQualityPercent(score: number | null): string | null {
  if (score === null || !Number.isFinite(score)) return null;
  return `${Math.round(score * 100)}%`;
}

export function formatEvidenceRefSummary(refs: EvidenceRef[]): string {
  if (!refs.length) return "No linked evidence frames.";
  return refs
    .map((r) => {
      const bits: string[] = [`frame ${r.frame_id.slice(0, 8)}…`];
      if (r.detection_labels?.length) bits.push(`objects: ${r.detection_labels.join(", ")}`);
      if (r.ocr_snippets?.length) bits.push(`text: ${r.ocr_snippets.join(" · ")}`);
      if (r.relevance_score !== null) bits.push(`relevance ${Math.round(r.relevance_score * 100)}%`);
      return bits.join(" — ");
    })
    .join("; ");
}

export function filterFrames(frames: FramePreview[], needle: string): FramePreview[] {
  const q = needle.trim().toLocaleLowerCase();
  if (!q) return frames;
  return frames.filter(
    (f) =>
      f.detection_preview.some((l) => l.toLocaleLowerCase().includes(q)) ||
      f.ocr_preview.some((t) => t.toLocaleLowerCase().includes(q)),
  );
}

export function filterHistory(items: HistoryItem[], needle: string): HistoryItem[] {
  const q = needle.trim().toLocaleLowerCase();
  if (!q) return items;
  return items.filter(
    (h) =>
      h.question_text.toLocaleLowerCase().includes(q) ||
      h.answer_text.toLocaleLowerCase().includes(q),
  );
}
