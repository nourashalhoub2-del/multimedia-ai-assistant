import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  ApiError,
  createViewerClient,
  isSessionId,
  isViewerCredential,
  normalizeBaseUrl,
  type ApiErrorKind,
  type Capabilities,
  type ComponentState,
  type FramePreview,
  type HistoryItem,
  type Session,
  type ViewerClient,
  type Health,
} from "../api/client";
import EvidenceTimeline from "./EvidenceTimeline";

const ERROR_TEXT: Record<ApiErrorKind, string> = {
  unauthorized: "The viewer credential is invalid, expired or revoked. Ask the session owner for a new one.",
  forbidden: "This credential is not allowed to view this session.",
  not_found: "That session was not found.",
  rate_limited: "Too many requests. Wait a moment, then refresh.",
  unavailable: "The ViewSense backend is unavailable. Check that it is running and reachable.",
  invalid_response: "The backend returned an unexpected response. Nothing is shown to avoid displaying wrong data.",
  network: "The backend could not be reached. Check the address and your network.",
  timeout: "The backend did not answer in time.",
  aborted: "The request was cancelled.",
  bad_request: "Check the backend address, session ID and viewer credential.",
};

type Loaded = {
  session: Session;
  frames: FramePreview[];
  framesCursor: string | null;
  history: HistoryItem[];
  historyCursor: string | null;
  capabilities: Capabilities | null;
  health: Health | null;
  loadedAt: Date;
};

const PAGE_SIZE = 20;
const AUTO_REFRESH_MS = 15_000;

const STATE_TEXT: Record<ComponentState["state"], string> = {
  not_configured: "Not configured",
  not_loaded: "Configured, not loaded yet",
  ready: "Ready",
  unavailable: "Unavailable",
};

function describeComponent(component: ComponentState): string {
  if (component.state === "not_configured") return STATE_TEXT.not_configured;
  const reason = component.reason ? ` (${component.reason.replaceAll("_", " ")})` : "";
  return `${STATE_TEXT[component.state]}: ${component.provider}${reason}`;
}

function matches(filter: string, ...values: string[]): boolean {
  const needle = filter.trim().toLocaleLowerCase();
  return !needle || values.some((v) => v.toLocaleLowerCase().includes(needle));
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

export default function SessionViewer() {
  const [baseUrl, setBaseUrl] = useState(import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1/");
  const [sessionId, setSessionId] = useState("");
  const [credential, setCredential] = useState("");
  const [client, setClient] = useState<ViewerClient | null>(null);
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState<ApiErrorKind | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState<"frames" | "history" | null>(null);
  const [filter, setFilter] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(false);
  const inFlight = useRef<AbortController | null>(null);

  const formValid = normalizeBaseUrl(baseUrl) !== null && isSessionId(sessionId) && isViewerCredential(credential);

  const load = useCallback(async (target: ViewerClient) => {
    inFlight.current?.abort();
    const controller = new AbortController();
    inFlight.current = controller;
    setLoading(true);
    setError(null);
    try {
      const [session, frames, history, capabilities] = await Promise.all([
        target.getSession(controller.signal),
        target.listFrames(PAGE_SIZE, controller.signal),
        target.listHistory(PAGE_SIZE, controller.signal),
        // Capabilities are informative only: their failure never blocks session data.
        target.getCapabilities(controller.signal).catch(() => null),
      ]);
      const health = await target.getHealth(controller.signal).catch(() => null);
      setData({
        session,
        frames: frames.frames,
        framesCursor: frames.next_cursor,
        history: history.items,
        historyCursor: history.next_cursor,
        capabilities,
        health,
        loadedAt: new Date(),
      });
    } catch (caught) {
      const kind = caught instanceof ApiError ? caught.kind : "invalid_response";
      if (kind !== "aborted") {
        setError(kind);
        setData(null); // never keep showing data the credential may no longer cover
      }
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null;
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => () => inFlight.current?.abort(), []);

  // Opt-in polling: only while the session is active and the tab is visible.
  const sessionActive = data?.session.status === "active";
  useEffect(() => {
    if (!client || !autoRefresh || !sessionActive) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible" && !inFlight.current) void load(client);
    }, AUTO_REFRESH_MS);
    return () => clearInterval(timer);
  }, [client, autoRefresh, sessionActive, load]);

  async function loadMore(kind: "frames" | "history") {
    if (!client || !data) return;
    const cursor = kind === "frames" ? data.framesCursor : data.historyCursor;
    if (!cursor) return;
    setLoadingMore(kind);
    try {
      if (kind === "frames") {
        const page = await client.listFrames(PAGE_SIZE, undefined, cursor);
        setData((d) => (d ? { ...d, frames: [...d.frames, ...page.frames], framesCursor: page.next_cursor } : d));
      } else {
        const page = await client.listHistory(PAGE_SIZE, undefined, cursor);
        setData((d) => (d ? { ...d, history: [...d.history, ...page.items], historyCursor: page.next_cursor } : d));
      }
    } catch (caught) {
      const errorKind = caught instanceof ApiError ? caught.kind : "invalid_response";
      setError(errorKind);
      if (errorKind === "unauthorized" || errorKind === "forbidden") setData(null);
    } finally {
      setLoadingMore(null);
    }
  }

  function connect(event: FormEvent) {
    event.preventDefault();
    try {
      const next = createViewerClient({ baseUrl, sessionId, credential });
      setClient(next);
      setCredential(""); // the client holds it in a closure; clear the visible field
      void load(next);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.kind : "bad_request");
    }
  }

  function disconnect() {
    inFlight.current?.abort();
    setClient(null);
    setData(null);
    setError(null);
    setCredential("");
    setAutoRefresh(false);
    setFilter("");
  }

  const onTimelineAuthError = useCallback((kind: ApiErrorKind) => {
    setError(kind);
    setData(null); // credential expired/revoked: stop showing session data
  }, []);

  const frames = data ? data.frames.filter((f) => matches(filter, ...f.detection_preview, ...f.ocr_preview)) : [];
  const history = data
    ? data.history.filter((h) => matches(filter, h.question_text, h.answer_text))
    : [];

  if (!client) {
    return (
      <section className="panel" aria-labelledby="connect-title">
        <h1 id="connect-title">View a session</h1>
        <p className="muted">
          Read-only. Ask the person using ViewSense to create a viewer credential for their session.
          The credential stays in this tab's memory only and is never saved.
        </p>
        <form className="connect-form" onSubmit={connect} noValidate>
          <label htmlFor="api-base">Backend address</label>
          <input id="api-base" type="url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} autoComplete="off" spellCheck={false} />
          <label htmlFor="session-id">Session ID</label>
          <input id="session-id" value={sessionId} onChange={(e) => setSessionId(e.target.value)} autoComplete="off" spellCheck={false} aria-describedby="session-id-hint" />
          <p id="session-id-hint" className="hint">A UUID shown by the session owner.</p>
          <label htmlFor="viewer-credential">Viewer credential</label>
          <input id="viewer-credential" type="password" value={credential} onChange={(e) => setCredential(e.target.value)} autoComplete="off" spellCheck={false} aria-describedby="credential-hint" />
          <p id="credential-hint" className="hint">Starts with vs_. Never paste an owner credential here.</p>
          <button type="submit" disabled={!formValid}>Connect</button>
        </form>
        {error && <p role="alert" className="error">{ERROR_TEXT[error]}</p>}
      </section>
    );
  }

  return (
    <section className="panel" aria-labelledby="session-title" aria-busy={loading}>
      <div className="panel-header">
        <h1 id="session-title">Session</h1>
        <div className="actions">
          <button type="button" onClick={() => void load(client)} disabled={loading}>Refresh</button>
          <label className="toggle">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              disabled={!sessionActive}
            />
            Auto-refresh every 15 s
          </label>
          <button type="button" className="secondary" onClick={disconnect}>Disconnect</button>
        </div>
      </div>
      <p role="status" aria-live="polite" className="muted">
        {loading ? "Loading session data…" : data ? `Live backend data, loaded ${data.loadedAt.toLocaleTimeString()}.` : ""}
      </p>
      {error && <p role="alert" className="error">{ERROR_TEXT[error]}</p>}
      {data && (
        <>
          <dl className="facts">
            <div>
              <dt>Status</dt>
              <dd><span className={`badge badge-${data.session.status}`}>{data.session.status}</span></dd>
            </div>
            <div><dt>Expires</dt><dd>{formatTime(data.session.expires_at)}</dd></div>
            <div><dt>Camera consent</dt><dd>{data.session.consent.camera ? "Given" : "Not given"}</dd></div>
            <div><dt>Live stream consent</dt><dd>{data.session.consent.live_stream ? "Given" : "Not given"}</dd></div>
            <div><dt>Media stored</dt><dd>No (not supported)</dd></div>
          </dl>
          <p className="muted">Live video is not shown: streaming is disabled until LiveKit is verified.</p>

          <h2>Assistant capabilities</h2>
          {data.capabilities ? (
            <>
              <dl className="facts">
                <div><dt>Object detection</dt><dd>{describeComponent(data.capabilities.object_detection)}</dd></div>
                <div><dt>Text reading (OCR)</dt><dd>{describeComponent(data.capabilities.ocr)}</dd></div>
                <div><dt>Frame analysis</dt><dd>{data.capabilities.frame_ingestion_enabled ? "Enabled (development)" : "Disabled"}</dd></div>
                <div><dt>Answers</dt><dd>{data.capabilities.answer_provider} ({data.capabilities.answer_languages.join(", ")})</dd></div>
                <div><dt>Speech</dt><dd>{describeComponent(data.capabilities.speech_to_text)}</dd></div>
              </dl>
              <p className="hint">{data.capabilities.note}</p>
            </>
          ) : (
            <p className="empty">Capability information is not available from this backend.</p>
          )}

          <p className="muted connectivity">
            Backend: {data.health ? `reachable (${data.health.service} ${data.health.version}, ${data.health.environment})` : "health check failed"}
          </p>

          {client && (
            <EvidenceTimeline client={client} refreshToken={data.loadedAt.getTime()} onAuthError={onTimelineAuthError} />
          )}

          <label htmlFor="evidence-filter" className="filter-label">Filter answers and the frame summary</label>
          <input
            id="evidence-filter"
            className="filter-input"
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="e.g. door, EXIT"
            autoComplete="off"
          />

          <details className="frame-summary">
          <summary>Frame summary ({data.frames.length} loaded)</summary>
          {data.frames.length === 0 ? (
            <p className="empty">No evidence has been recorded for this session.</p>
          ) : frames.length === 0 ? (
            <p className="empty">No loaded evidence matches the filter.</p>
          ) : (
            <ul className="evidence-list">
              {frames.map((frame) => (
                <li key={frame.frame_id}>
                  <time dateTime={frame.captured_at}>{formatTime(frame.captured_at)}</time>
                  <p><strong>Objects:</strong> {frame.detection_preview.length ? frame.detection_preview.join(", ") : "none detected"}</p>
                  <p dir="auto"><strong>Text:</strong> {frame.ocr_preview.length ? frame.ocr_preview.map((t) => `"${t}"`).join(", ") : "none read"}</p>
                  {frame.quality_score !== null && (
                    <p className="muted">Image quality estimate: {Math.round(frame.quality_score * 100)}%</p>
                  )}
                </li>
              ))}
            </ul>
          )}
          {data.framesCursor && (
            <button type="button" className="secondary" onClick={() => void loadMore("frames")} disabled={loadingMore !== null}>
              {loadingMore === "frames" ? "Loading…" : "Load older evidence"}
            </button>
          )}
          </details>

          <h2>Questions and answers</h2>
          {data.history.length === 0 ? (
            <p className="empty">No questions have been asked in this session.</p>
          ) : history.length === 0 ? (
            <p className="empty">No loaded answers match the filter.</p>
          ) : (
            <ul className="history-list">
              {history.map((item) => (
                <li key={item.answer_id} lang={item.language} dir={item.language === "ar" ? "rtl" : "ltr"}>
                  <time dateTime={item.created_at}>{formatTime(item.created_at)}</time>
                  <p><strong>Q:</strong> {item.question_text}</p>
                  <p><strong>A:</strong> {item.answer_text}</p>
                  <p className={`uncertainty uncertainty-${item.uncertainty.level}`}>
                    Uncertainty: {item.uncertainty.level}
                    {item.uncertainty.reason_code ? ` — ${item.uncertainty.reason_code.replaceAll("_", " ")}` : ""}
                    {" "}({item.evidence_refs.length} evidence frame{item.evidence_refs.length === 1 ? "" : "s"})
                  </p>
                </li>
              ))}
            </ul>
          )}
          {data.historyCursor && (
            <button type="button" className="secondary" onClick={() => void loadMore("history")} disabled={loadingMore !== null}>
              {loadingMore === "history" ? "Loading…" : "Load older answers"}
            </button>
          )}
        </>
      )}
    </section>
  );
}
