/**
 * Pure view helpers for the compact dashboard layout (no React, unit-tested).
 * Wording stays descriptive: nothing here claims a scene is safe or navigable.
 */
import type { AnalysisRun, Capabilities, Observation, Session } from "../api/client";

export type Tone = "muted" | "error";

export interface StepNote {
  text: string;
  tone: Tone;
}

/** Status of one analysis step, or null when it ran normally. */
export function analysisStepNote(run: AnalysisRun | null, kind: "Objects" | "Text"): StepNote | null {
  if (!run) return null;
  if (run.status === "skipped") {
    // OCR runs on a 5 s cadence by design: an expected skip, shown in grey.
    return {
      text: run.issue === "cadence_5s" && kind === "Text" ? "Text: skipped (read every 5 s)" : `${kind}: skipped`,
      tone: "muted",
    };
  }
  if (run.status === "unavailable") {
    return { text: `${kind}: not analysed (${run.provider} unavailable)`, tone: "muted" };
  }
  if (run.status === "failed") {
    return {
      text: `${kind}: analysis failed${run.issue ? ` (${run.issue.replaceAll("_", " ")})` : ""}`,
      tone: "error",
    };
  }
  return null;
}

const QUALITY_TEXT: Record<string, string> = {
  image_too_dark: "Too dark",
  image_blurry: "Blurry",
  image_mild_blur: "Mild blur (some details may be unclear)",
  image_overexposed: "Too bright",
};

export function qualityText(issues: string[]): string {
  return issues
    .filter((q) => q !== "image_blurry" || !issues.includes("image_mild_blur"))
    .map((q) => QUALITY_TEXT[q] ?? q.replaceAll("_", " ")).join(", ");
}

export function countLabels(observation: Observation): string {
  const counts = new Map<string, number>();
  for (const d of observation.detections) counts.set(d.label, (counts.get(d.label) ?? 0) + 1);
  return [...counts.entries()].map(([label, n]) => (n > 1 ? `${label} ×${n}` : label)).join(", ");
}

export interface ObservationSummary {
  objects: string;
  text: string[];
  notes: StepNote[];
  quality: string;
}

export function summarizeObservation(o: Observation): ObservationSummary {
  const objects = o.detections.length
    ? countLabels(o)
    : o.detection?.status === "ok"
      ? "No objects"
      : "Objects not analysed";
  const notes = [analysisStepNote(o.detection, "Objects"), analysisStepNote(o.ocr, "Text")].filter(
    (n): n is StepNote => n !== null,
  );
  return { objects, text: o.ocr_lines.map((l) => l.text), notes, quality: qualityText(o.quality_issues) };
}

function signature(s: ObservationSummary): string {
  return JSON.stringify([s.objects, s.text, s.notes, s.quality]);
}

export interface TimelineRow {
  key: string;
  summary: ObservationSummary;
  /** Observations collapsed into this row (in list order, first is the anchor). */
  observations: Observation[];
}

/** Incoming records replace duplicate IDs, including refreshed captures. */
export function mergeObservations(previous: Observation[], incoming: Observation[]): Observation[] {
  const records = new Map(previous.map(o => [o.observation_id, o]));
  incoming.forEach(o => records.set(o.observation_id, o));
  return [...records.values()];
}

/** Collapse consecutive observations whose visible summary is identical. */
export function groupTimelineRows(observations: Observation[]): TimelineRow[] {
  const rows: TimelineRow[] = [];
  let lastSig: string | null = null;
  for (const o of mergeObservations([], observations)) {
    const summary = summarizeObservation(o);
    const sig = signature(summary);
    const prev = rows[rows.length - 1];
    if (prev && sig === lastSig) {
      prev.observations.push(o);
    } else {
      rows.push({ key: o.observation_id, summary, observations: [o] });
      lastSig = sig;
    }
  }
  return rows;
}

/** Keep overlapping groups mounted when a new first observation arrives. */
export function retainTimelineRowKeys(previous: TimelineRow[], next: TimelineRow[]): TimelineRow[] {
  const used = new Set<string>();
  return next.map(row => {
    const ids = new Set(row.observations.map(o => o.observation_id));
    const match = previous.find(old => !used.has(old.key) && old.observations.some(o => ids.has(o.observation_id)));
    let key = match?.key ?? row.key;
    if (used.has(key)) key += ":" + row.observations[0].captured_at;
    used.add(key);
    return { ...row, key };
  });
}

export function storedTimelineItems(items: Observation[], enabled: boolean, expiresAt: string, now = Date.now(), rejected: ReadonlySet<string> = new Set()): Observation[] {
  return items.filter(o => enabled && o.has_stored_image && Date.parse(expiresAt) > now
    && Date.parse(o.captured_at) + 180_000 > now && !rejected.has(o.observation_id + ":" + o.captured_at));
}

/** e.g. "No objects (×4)"; a single row has no count. */
export function rowTitle(row: TimelineRow): string {
  const n = row.observations.length;
  return n > 1 ? `${row.summary.objects} (×${n})` : row.summary.objects;
}

/** Keep whichever observation was captured later (incoming wins ties). */
export function pickNewerObservation(current: Observation | null, incoming: Observation | null): Observation | null {
  if (!incoming) return current;
  if (!current) return incoming;
  const a = Date.parse(current.captured_at);
  const b = Date.parse(incoming.captured_at);
  if (Number.isNaN(b)) return current;
  if (Number.isNaN(a)) return incoming;
  return b >= a ? incoming : current;
}

export type ConnectionTone = "ok" | "idle" | "error";

export function connectionStatus(args: {
  connected: boolean;
  session: Session | null;
  hasError: boolean;
}): { label: string; tone: ConnectionTone } {
  if (!args.connected) return { label: "Disconnected", tone: "idle" };
  if (args.hasError) return { label: "Error", tone: "error" };
  if (!args.session) return { label: "Connecting…", tone: "idle" };
  if (args.session.status === "ended") return { label: "Session ended", tone: "idle" };
  if (args.session.status === "expired") return { label: "Session expired", tone: "idle" };
  return { label: "Connected", tone: "ok" };
}

/** Why the live video is not shown, or null when streaming is allowed. */
export function liveOffReason(session: Session, capabilities: Capabilities | null): string | null {
  if (session.status !== "active") return "Session not active";
  if (!session.consent.live_stream) return "No live-stream consent";
  if (!capabilities?.media_streaming_enabled) return "Streaming off on backend";
  return null;
}

export function shortTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime())
    ? iso
    : date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

/** Flatten a small metrics object into readable "key: value" lines (numbers/strings/bools only). */
export function metricLines(metrics: Record<string, unknown> | null | undefined, prefix = ""): string[] {
  if (!metrics) return [];
  const lines: string[] = [];
  for (const [key, value] of Object.entries(metrics)) {
    const name = `${prefix}${key.replaceAll("_", " ")}`;
    if (typeof value === "number" || typeof value === "string" || typeof value === "boolean") {
      lines.push(`${name}: ${String(value)}`);
    } else if (Array.isArray(value)) {
      lines.push(`${name}: ${value.map(String).join(", ") || "none"}`);
    } else if (value && typeof value === "object" && prefix.split(" › ").length < 3) {
      lines.push(...metricLines(value as Record<string, unknown>, `${name} › `));
    }
  }
  return lines;
}
