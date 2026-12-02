/**
 * Typed client for the EXISTING ViewSense backend read endpoints
 * (docs/api-contract.md, docs/session-auth-contract.md).
 *
 * Authentication: a read-only *viewer* credential issued by the session owner
 * (POST /sessions/{id}/viewer-grants). It is held in memory by the caller,
 * sent only in the Authorization header, and never logged, stored or put in a
 * URL. No endpoint here can start a camera, stream or change consent.
 */

export type SessionStatus = "active" | "ended" | "expired";
export type UncertaintyLevel = "low" | "medium" | "high";

export interface Consent {
  policy_version: string;
  camera: boolean;
  microphone: boolean;
  live_stream: boolean;
  image_storage?: boolean;
  media_persistence: boolean;
  recorded_at: string;
}

export interface Session {
  session_id: string;
  status: SessionStatus;
  room_name: string;
  created_at: string;
  expires_at: string;
  ended_at: string | null;
  consent: Consent;
}

export interface FramePreview {
  frame_id: string;
  captured_at: string;
  quality_score: number | null;
  ocr_preview: string[];
  detection_preview: string[];
}

export interface FramesPage {
  session_id: string;
  frames: FramePreview[];
  next_cursor: string | null;
}

export interface EvidenceRef {
  frame_id: string;
  captured_at: string;
  relevance_score: number | null;
  ocr_snippets: string[] | null;
  detection_labels: string[] | null;
}

export interface HistoryItem {
  answer_id: string;
  session_id: string;
  question_text: string;
  answer_text: string;
  answer_source?: "template" | "generation" | "formatted_generation" | "verified_enrichment" | null;
  generation_status?: "not_requested" | "attempted" | "accepted" | "partial_verified" | "rejected" | "fallback" | null;
  fallback_reason?: string | null;
  generation_eligibility_reason?: string | null;
  language: string;
  uncertainty: { level: UncertaintyLevel; reason_code: string | null; message: string };
  evidence_refs: EvidenceRef[];
  created_at: string;
}

export interface HistoryPage {
  session_id: string;
  items: HistoryItem[];
  next_cursor: string | null;
}

export interface BoundingBox {
  x_min: number;
  y_min: number;
  x_max: number;
  y_max: number;
  coordinate_space?: "normalized_image";
}

export interface Detection { label: string; confidence: number; bbox: BoundingBox }

export interface OcrLine { text: string; confidence: number; language: string | null; bbox: BoundingBox }

export interface AnalysisRun {
  provider: string;
  model_version: string | null;
  status: "ok" | "skipped" | "unavailable" | "failed";
  latency_ms?: number | null;
  issue?: string | null;
}

/** GET /sessions/{id}/observations: derived evidence only (no images). */
export interface Observation {
  has_stored_image?: boolean;
  observation_id: string;
  captured_at: string;
  detections: Detection[];
  ocr_lines: OcrLine[];
  quality_score: number | null;
  quality_issues: string[];
  /** Pre-analysis enhancement of the OCR/detection copy, e.g. "clahe+gamma"; absent/null = original. */
  enhancement?: string | null;
  detection: AnalysisRun | null;
  ocr: AnalysisRun | null;
}

export interface ObservationsPage {
  session_id: string;
  observations: Observation[];
  next_cursor: string | null;
}

export interface SemanticFrameMatch {
  observation_id: string;
  captured_at: string;
  objects: string[];
  text: string[];
  /** Positive cosine similarity, not confidence. */
  similarity: number;
}

export interface SemanticSearchResponse {
  session_id: string;
  matches: SemanticFrameMatch[];
}

export interface ProactiveAlert {
  event_id: string;
  seq: number;
  session_id: string;
  timestamp: string;
  alert_type: "proximity" | "closed_door" | "camera_blocked" | "wall" | "sign" | "new_text" | "new_object" | "scene_change";
  severity?: "information" | "warning";
  uncertain?: boolean;
  message: string;
  spoken_message?: string | null;
  value?: string | null;
  frame_id: string;
  confidence: number;
  announce: boolean;
}

export interface AlertsPage {
  session_id: string;
  enabled: boolean;
  alerts: ProactiveAlert[];
  next_after_seq: number;
}

export interface ObservationFilter {
  stored_images_only?: boolean;
  current?: boolean;
  labels?: string[];
  text?: string;
  order?: "desc" | "asc";
  cursor?: string | null;
  limit?: number;
}

export interface Health { status: string; service: string; version: string; environment: string }

export type ComponentStateName = "not_configured" | "not_loaded" | "loading" | "ready" | "unavailable";

export interface ComponentState {
  provider: string;
  state: ComponentStateName;
  reason: string | null;
}

/** GET /capabilities: configuration states only (no paths, keys or session data). */
export interface Capabilities {
  frame_ingestion_enabled: boolean;
  media_streaming_enabled: boolean;
  proactive_alerts_enabled?: boolean;
  answer_provider: string;
  vision_language_model?: ComponentState | null;
  generation_worker_busy?: boolean;
  answer_languages: string[];
  answer_language_certification?: Record<string, string>;
  text_to_speech_arabic?: {
    demo_status?: string;
    english_configured?: boolean;
    arabic_configured?: boolean;
  } | null;
  decoder: ComponentState;
  object_detection: ComponentState;
  ocr: ComponentState;
  speech_to_text: ComponentState;
  text_to_speech: ComponentState;
  image_embeddings?: ComponentState;
  voice_questions_enabled?: boolean;
  /** Aggregates only (counts, ms); present when frame ingestion is enabled. */
  vision_metrics?: Record<string, unknown> | null;
  /** Counts only, never room names. */
  livekit?: Record<string, unknown> | null;
  note: string;
}

export type ApiErrorKind =
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "rate_limited"
  | "unavailable"
  | "invalid_response"
  | "network"
  | "timeout"
  | "aborted"
  | "bad_request";

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly retryAfterSeconds: number | null;

  constructor(kind: ApiErrorKind, status: number | null, retryAfterSeconds: number | null = null) {
    // The message never includes response bodies or credentials.
    super(`ViewSense API request failed: ${kind}`);
    this.name = "ApiError";
    this.kind = kind;
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const CREDENTIAL = /^vs_[A-Za-z0-9_-]{20,128}$/;

export function isSessionId(value: string): boolean {
  return UUID_V4.test(value.trim());
}

export function isViewerCredential(value: string): boolean {
  return CREDENTIAL.test(value.trim());
}

/**
 * Accepts http(s) base URLs only; normalizes to a trailing slash for `new URL(..., base)`.
 * Host-only URLs (no path) default to `/api/v1/` to match the ViewSense contract.
 */
export function normalizeBaseUrl(value: string): string | null {
  try {
    const url = new URL(value.trim());
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    if (url.username || url.password || url.search || url.hash) return null;
    let path = url.pathname;
    if (!path || path === "/") {
      path = "/api/v1/";
    } else {
      path = path.endsWith("/") ? path : `${path}/`;
    }
    return `${url.origin}${path}`;
  } catch {
    return null;
  }
}

export function errorKindForStatus(status: number): ApiErrorKind {
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 429) return "rate_limited";
  if (status >= 500) return "unavailable";
  return "bad_request";
}

export interface ViewerClient {
  getStoredImage(observationId: string, signal?: AbortSignal, capturedAt?: string): Promise<Blob | null>;
  getSession(signal?: AbortSignal): Promise<Session>;
  listFrames(limit?: number, signal?: AbortSignal, cursor?: string | null): Promise<FramesPage>;
  listHistory(limit?: number, signal?: AbortSignal, cursor?: string | null): Promise<HistoryPage>;
  /** Public endpoint: sent WITHOUT the viewer credential. */
  getCapabilities(signal?: AbortSignal): Promise<Capabilities>;
  /** Public endpoint: sent WITHOUT the viewer credential. */
  getHealth(signal?: AbortSignal): Promise<Health>;
  listObservations(filter: ObservationFilter, signal?: AbortSignal): Promise<ObservationsPage>;
  searchFramesByMeaning(text: string, limit?: number, signal?: AbortSignal): Promise<SemanticSearchResponse>;
  listAlerts(afterSeq?: number, signal?: AbortSignal): Promise<AlertsPage>;
}

// Cursors are opaque server strings; bound their size before echoing them back.
const MAX_CURSOR_LENGTH = 200;

export function createViewerClient(options: {
  baseUrl: string;
  sessionId: string;
  credential: string;
  timeoutMs?: number;
  fetchImpl?: typeof fetch;
}): ViewerClient {
  const base = normalizeBaseUrl(options.baseUrl);
  if (!base) throw new ApiError("bad_request", null);
  if (!isSessionId(options.sessionId) || !isViewerCredential(options.credential)) {
    throw new ApiError("bad_request", null);
  }
  const sessionId = options.sessionId.trim().toLowerCase();
  const authorization = `Bearer ${options.credential.trim()}`;
  const timeoutMs = options.timeoutMs ?? 10_000;
  const doFetch = options.fetchImpl ?? fetch.bind(globalThis);

  async function get<T>(
    path: string,
    params: Record<string, string | string[]>,
    signal?: AbortSignal,
    authenticated = true,
  ): Promise<T> {
    const url = new URL(path, base!);
    for (const [key, value] of Object.entries(params)) {
      if (Array.isArray(value)) for (const item of value) url.searchParams.append(key, item);
      else url.searchParams.set(key, value);
    }
    const timeout = new AbortController();
    const timer = setTimeout(() => timeout.abort(), timeoutMs);
    const onAbort = () => timeout.abort();
    signal?.addEventListener("abort", onAbort, { once: true });
    let response: Response;
    try {
      response = await doFetch(url, {
        method: "GET",
        headers: authenticated
          ? { Authorization: authorization, Accept: "application/json" }
          : { Accept: "application/json" },
        signal: timeout.signal,
        credentials: "omit",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
    } catch {
      if (signal?.aborted) throw new ApiError("aborted", null);
      if (timeout.signal.aborted) throw new ApiError("timeout", null);
      throw new ApiError("network", null);
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
    }
    if (!response.ok) {
      const retry = Number.parseInt(response.headers.get("Retry-After") ?? "", 10);
      throw new ApiError(errorKindForStatus(response.status), response.status, Number.isFinite(retry) ? retry : null);
    }
    try {
      return (await response.json()) as T;
    } catch {
      throw new ApiError("invalid_response", response.status);
    }
  }

  async function post<T>(path: string, body: Record<string, unknown>, signal?: AbortSignal): Promise<T> {
    const url = new URL(path, base!);
    const timeout = new AbortController();
    const timer = setTimeout(() => timeout.abort(), timeoutMs);
    const onAbort = () => timeout.abort();
    signal?.addEventListener("abort", onAbort, { once: true });
    try {
      const response = await doFetch(url, {
        method: "POST",
        headers: { Authorization: authorization, Accept: "application/json", "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: timeout.signal,
        credentials: "omit",
        cache: "no-store",
        referrerPolicy: "no-referrer",
      });
      if (!response.ok) {
        const retry = Number.parseInt(response.headers.get("Retry-After") ?? "", 10);
        throw new ApiError(errorKindForStatus(response.status), response.status, Number.isFinite(retry) ? retry : null);
      }
      return (await response.json()) as T;
    } catch (caught) {
      if (caught instanceof ApiError) throw caught;
      if (signal?.aborted) throw new ApiError("aborted", null);
      if (timeout.signal.aborted) throw new ApiError("timeout", null);
      throw new ApiError("network", null);
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
    }
  }

  const clamp = (limit: number) => String(Math.min(100, Math.max(1, Math.trunc(limit))));
  const pageParams = (limit: number, cursor?: string | null): Record<string, string> => {
    const params: Record<string, string> = { session_id: sessionId, limit: clamp(limit) };
    if (cursor) {
      if (cursor.length > MAX_CURSOR_LENGTH) throw new ApiError("bad_request", null);
      params.cursor = cursor;
    }
    return params;
  };

  return {
    async getStoredImage(observationId, signal, capturedAt) {
      if (!isSessionId(observationId)) throw new ApiError("bad_request", null);
      if (signal?.aborted) throw new ApiError("aborted", null);
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      const abort = () => controller.abort();
      signal?.addEventListener("abort", abort, { once: true });
      try {
        const response = await doFetch(new URL(
          `sessions/${sessionId}/observations/${observationId}/image${capturedAt ? `?captured_at=${encodeURIComponent(capturedAt)}` : ""}`, base!), {
          method: "GET", headers: { Authorization: authorization, Accept: "image/jpeg" },
          signal: controller.signal, credentials: "omit", cache: "no-store",
          referrerPolicy: "no-referrer", redirect: "error",
        });
        if (response.status === 404) return null;
        if (!response.ok) throw new ApiError(errorKindForStatus(response.status), response.status);
        if (response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== "image/jpeg") {
          throw new ApiError("invalid_response", response.status);
        }
        const blob = await response.blob();
        const magic = new Uint8Array(await blob.slice(0, 3).arrayBuffer());
        if (!blob.size || blob.size > 200_000 || magic[0] !== 255 || magic[1] !== 216 || magic[2] !== 255) {
          throw new ApiError("invalid_response", response.status);
        }
        if (signal?.aborted) throw new ApiError("aborted", null);
        if (controller.signal.aborted) throw new ApiError("timeout", null);
        return blob;
      } catch (caught) {
        if (caught instanceof ApiError) throw caught;
        if (signal?.aborted) throw new ApiError("aborted", null);
        if (controller.signal.aborted) throw new ApiError("timeout", null);
        throw new ApiError("network", null);
      } finally {
        clearTimeout(timer);
        signal?.removeEventListener("abort", abort);
      }
    },
    async getSession(signal) {
      const session = await get<Session>(`sessions/${sessionId}`, {}, signal);
      if (session?.session_id !== sessionId) throw new ApiError("invalid_response", 200);
      return session;
    },
    async listFrames(limit = 20, signal, cursor) {
      const page = await get<FramesPage>("frames", pageParams(limit, cursor), signal);
      if (!Array.isArray(page?.frames)) throw new ApiError("invalid_response", 200);
      if (page.session_id !== sessionId) throw new ApiError("invalid_response", 200);
      return page;
    },
    async listHistory(limit = 20, signal, cursor) {
      const page = await get<HistoryPage>("history", pageParams(limit, cursor), signal);
      if (!Array.isArray(page?.items)) throw new ApiError("invalid_response", 200);
      if (page.session_id !== sessionId) throw new ApiError("invalid_response", 200);
      return page;
    },
    async getHealth(signal) {
      const health = await get<Health>("health", {}, signal, false);
      if (health?.status !== "ok") throw new ApiError("invalid_response", 200);
      return health;
    },
    async listObservations(filter, signal) {
      const params: Record<string, string | string[]> = { limit: clamp(filter.limit ?? 20), order: filter.order ?? "desc" };
      if (filter.current) params.current = "true";
      if (filter.stored_images_only) params.stored_images_only = "true";
      const labels = (filter.labels ?? []).map((l) => l.trim().toLowerCase()).filter((l) => l && l.length <= 64).slice(0, 10);
      if (labels.length) params.label = labels;
      const text = filter.text?.trim();
      if (text) params.text = text.slice(0, 100);
      if (filter.cursor) {
        if (filter.cursor.length > MAX_CURSOR_LENGTH) throw new ApiError("bad_request", null);
        params.cursor = filter.cursor;
      }
      const page = await get<ObservationsPage>(`sessions/${sessionId}/observations`, params, signal);
      if (!Array.isArray(page?.observations)) throw new ApiError("invalid_response", 200);
      return page;
    },
    async searchFramesByMeaning(text, limit = 12, signal) {
      const query = text.trim();
      if (!query || query.length > 200) throw new ApiError("bad_request", null);
      const page = await post<SemanticSearchResponse>(
        `sessions/${sessionId}/semantic-search`,
        { text: query, limit: Math.min(20, Math.max(1, Math.trunc(limit))) },
        signal,
      );
      if (page?.session_id !== sessionId || !Array.isArray(page.matches)) {
        throw new ApiError("invalid_response", 200);
      }
      return page;
    },
    async listAlerts(afterSeq = 0, signal) {
      const page = await get<AlertsPage>(
        `sessions/${sessionId}/alerts`,
        { after_seq: String(Math.max(0, Math.trunc(afterSeq))), limit: "50" },
        signal,
      );
      if (page?.session_id !== sessionId || !Array.isArray(page.alerts)) {
        throw new ApiError("invalid_response", 200);
      }
      return page;
    },
    async getCapabilities(signal) {
      const caps = await get<Capabilities>("capabilities", {}, signal, false);
      if (typeof caps?.frame_ingestion_enabled !== "boolean" || !caps.object_detection) {
        throw new ApiError("invalid_response", 200);
      }
      return caps;
    },
  };
}
