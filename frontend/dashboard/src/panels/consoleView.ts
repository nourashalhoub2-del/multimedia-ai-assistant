/**
 * Pure view helpers for the helper console (no React, unit-tested).
 * Wording is plain and descriptive: nothing here judges a scene as navigable,
 * and no credential or token is ever formatted for display.
 */
import type {
  ApiErrorKind,
  Capabilities,
  ComponentState,
  OcrLine,
  ProactiveAlert,
  Session,
  UncertaintyLevel,
} from "../api/client";
import type { LiveStreamPhase } from "../components/LiveStreamPanel";

// ---------- connection ----------------------------------------------------------------

export type ChipTone = "idle" | "connecting" | "live" | "ok" | "error";

export function connectionChip(args: {
  connected: boolean;
  loading: boolean;
  hasError: boolean;
  session: Session | null;
  streamPhase: LiveStreamPhase | "disabled";
}): { label: string; tone: ChipTone } {
  if (!args.connected) return { label: "Not connected", tone: "idle" };
  if (args.hasError) return { label: "Connection problem", tone: "error" };
  if (args.loading && !args.session) return { label: "Connecting", tone: "connecting" };
  if (!args.session) return { label: "Connecting", tone: "connecting" };
  if (args.session.status === "ended") return { label: "Session ended", tone: "idle" };
  if (args.session.status === "expired") return { label: "Session expired", tone: "idle" };
  if (args.streamPhase === "connected") return { label: "Live", tone: "live" };
  if (args.streamPhase === "connecting" || args.streamPhase === "fetching_token") {
    return { label: "Connecting", tone: "connecting" };
  }
  return { label: "Connected", tone: "ok" };
}

/** "Updated just now" / "Updated 12 s ago" / "Updated 3 min ago". */
export function updatedAgo(loadedAt: Date, now: Date): string {
  const seconds = Math.max(0, Math.round((now.getTime() - loadedAt.getTime()) / 1000));
  if (seconds < 2) return "Updated just now";
  if (seconds < 60) return `Updated ${seconds} s ago`;
  return `Updated ${Math.floor(seconds / 60)} min ago`;
}

/** First block of a UUID, enough to recognise a session on screen. */
export function shortSessionId(id: string): string {
  return id.split("-")[0]?.slice(0, 8) ?? id.slice(0, 8);
}

export const ERROR_TEXT: Record<ApiErrorKind, string> = {
  unauthorized: "The viewer credential is invalid, expired or revoked. Ask the phone user for a new QR code.",
  forbidden: "This credential cannot view this session.",
  not_found: "Session not found. Check the session ID.",
  rate_limited: "Too many requests. Wait a moment, then retry.",
  unavailable: "The backend is busy or unavailable. Retry in a moment.",
  invalid_response: "Unexpected backend response. Nothing is shown.",
  network: "Backend not reachable: check the laptop IP and that the backend is running.",
  timeout: "The backend took too long to answer. Check the network, then retry.",
  aborted: "Request cancelled.",
  bad_request: "Check the backend address, session ID and credential.",
};

// ---------- readable OCR --------------------------------------------------------------

const LETTER = /\p{L}/gu;
const ARABIC = /[؀-ۿ]/;
const VOWEL = /[aeiouyAEIOUY]/;

/**
 * True when an OCR line is worth showing: at least three letters, enough
 * confidence (more for short words), and not obvious noise such as "cORe"
 * (mixed case inside a word) or "xsdq" (Latin word without vowels).
 */
export function isReadableText(line: Pick<OcrLine, "text" | "confidence">): boolean {
  const text = line.text.trim();
  const letters = text.match(LETTER)?.length ?? 0;
  if (letters < 3) return false;
  const minConfidence = letters < 5 ? 0.8 : 0.6;
  if (line.confidence < minConfidence) return false;
  if (ARABIC.test(text)) return true;
  const words = text.split(/\s+/).filter((w) => /\p{L}/u.test(w));
  // A lower-case letter followed by an upper-case one inside a word ("cORe").
  if (words.some((w) => /\p{Ll}\p{Lu}/u.test(w))) return false;
  return words.some((w) => {
    const latin = w.replace(/[^A-Za-z]/g, "");
    return latin.length < 3 ? /\d/.test(w) || latin.length === 0 : VOWEL.test(latin);
  });
}

export function readableLines(lines: Pick<OcrLine, "text" | "confidence">[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const line of lines) {
    const text = line.text.trim();
    if (!isReadableText(line) || seen.has(text.toLowerCase())) continue;
    seen.add(text.toLowerCase());
    out.push(text);
  }
  return out;
}

// ---------- quality -------------------------------------------------------------------

const QUALITY_CHIPS: Record<string, string> = {
  image_too_dark: "Too dark",
  image_blurry: "Blurry",
  image_mild_blur: "Slightly blurry",
  image_overexposed: "Too bright",
};

export function qualityChips(issues: string[]): string[] {
  return issues
    .filter((q) => q !== "image_blurry" || !issues.includes("image_mild_blur"))
    .map((q) => QUALITY_CHIPS[q] ?? q.replace(/^image_/, "").replaceAll("_", " "));
}

// ---------- answers -------------------------------------------------------------------

export function certaintyBadge(level: UncertaintyLevel): { label: string; tone: "ok" | "warn" | "muted" } {
  if (level === "low") return { label: "Clear", tone: "ok" };
  if (level === "medium") return { label: "Partly sure", tone: "warn" };
  return { label: "Not sure", tone: "muted" };
}

// ---------- warnings ------------------------------------------------------------------

/** Same policy as the phone: only these are red warnings; everything else is information. */
const WARNING_TYPES = new Set(["wall", "closed_door", "camera_blocked"]);

export function alertTone(alert: Pick<ProactiveAlert, "alert_type" | "severity" | "value">): "warning" | "info" {
  if ((alert.severity ?? "warning") !== "warning") return "info";
  if (!WARNING_TYPES.has(alert.alert_type)) return "info";
  return alert.alert_type === "closed_door" && alert.value === "open door" ? "info" : "warning";
}

export const ALERT_ICON: Record<ProactiveAlert["alert_type"], string> = {
  wall: "▮",
  closed_door: "🚪",
  camera_blocked: "◼",
  sign: "🪧",
  proximity: "●",
  new_object: "＋",
  new_text: "T",
  scene_change: "↻",
};

// ---------- human wording ---------------------------------------------------------------

const LANGUAGE_NAMES: Record<string, string> = { en: "English", ar: "Arabic" };

/** "draft_provider_only_not_benchmarked" -> "draft"; "certified" -> "certified". */
export function certificationWord(code: string): string {
  const c = code.toLowerCase();
  if (c.includes("not_certified") || c.includes("uncertified")) return "not certified";
  if (c.includes("draft")) return "draft";
  if (c.includes("certified")) return "certified";
  if (c.includes("unsupported") || c.includes("disabled")) return "off";
  return c.replaceAll("_", " ");
}

export function languageCertification(map: Record<string, string> | undefined | null): string {
  if (!map || Object.keys(map).length === 0) return "—";
  return Object.entries(map)
    .map(([lang, code]) => `${LANGUAGE_NAMES[lang] ?? lang.toUpperCase()}: ${certificationWord(code)}`)
    .join(" · ");
}

export function languageNames(codes: string[]): string {
  return codes.map((c) => LANGUAGE_NAMES[c] ?? c.toUpperCase()).join(", ") || "—";
}

const COMPONENT_STATE: Record<ComponentState["state"], string> = {
  not_configured: "Off",
  not_loaded: "Ready to load",
  loading: "Loading",
  ready: "Ready",
  unavailable: "Unavailable",
};

export function componentStatus(component: ComponentState | null | undefined): { label: string; tone: ChipTone } {
  if (!component) return { label: "—", tone: "idle" };
  const label = COMPONENT_STATE[component.state];
  const tone: ChipTone = component.state === "ready" ? "ok"
    : component.state === "unavailable" ? "error"
    : component.state === "loading" ? "connecting" : "idle";
  return { label, tone };
}

export function consentLabel(given: boolean | undefined): string {
  return given ? "Allowed" : "Not allowed";
}

// ---------- system KPIs ---------------------------------------------------------------

export interface Kpi {
  label: string;
  value: string;
  hint?: string;
}

function num(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function ms(value: number | null): string {
  return value === null ? "—" : `${Math.round(value)} ms`;
}

const STREAM_TEXT: Record<LiveStreamPhase | "disabled", string> = {
  disabled: "Off",
  idle: "Idle",
  fetching_token: "Connecting",
  connecting: "Waiting for phone",
  connected: "Live",
  error: "Error",
  disconnected: "Ended",
};

export function systemKpis(caps: Capabilities | null, streamPhase: LiveStreamPhase | "disabled"): Kpi[] {
  const metrics = record(caps?.vision_metrics);
  const counters = record(metrics.counters);
  const latency = record(metrics.latency);
  const mean = (step: string) => num(record(latency[step]).mean_ms);
  const count = (key: string) => {
    const value = num(counters[key]);
    return value === null ? "—" : value.toLocaleString();
  };
  return [
    { label: "Frames analysed", value: count("completed_detection") },
    { label: "Avg detection", value: ms(mean("detection")) },
    { label: "Avg text reading", value: ms(mean("ocr")) },
    { label: "Avg embedding", value: ms(mean("embedding")) },
    { label: "Live stream", value: STREAM_TEXT[streamPhase] },
    { label: "Near-duplicates skipped", value: count("near_duplicate") },
    { label: "Quality-flagged frames", value: count("quality_flagged") },
  ];
}

// ---------- video ---------------------------------------------------------------------

/** CSS aspect-ratio for the stream; portrait phones stay tall. Default 3/4 until known. */
export function videoAspect(width: number, height: number): string {
  if (!(width > 0) || !(height > 0)) return "3 / 4";
  return `${Math.round(width)} / ${Math.round(height)}`;
}

/** Similarity in 0..1 for a meter (cosine can be slightly outside). */
export function similarityValue(similarity: number): number {
  if (!Number.isFinite(similarity)) return 0;
  return Math.min(1, Math.max(0, similarity));
}
