import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type FormEvent,
} from "react";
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
  type ProactiveAlert,
} from "../api/client";
import { AlertsPanel } from "./AlertsPanel";
import EvidenceTimeline from "./EvidenceTimeline";
import { FramesTimeline } from "./FramesTimeline";
import { LiveStreamPanel, type LiveStreamPhase } from "./LiveStreamPanel";
import { OperatorMessagingPanel } from "./OperatorMessagingPanel";
import { QaHistoryPanel } from "./QaHistoryPanel";
import {
  assertPollIntervalMs,
  DEFAULT_SESSION_POLL_MS,
  filterFrames,
  filterHistory,
} from "../panels/sessionData";
import type { SessionDataNotification } from "../livekit/sessionEvents";
import {
  connectValuesFromPaste,
  credentialValidationError,
  initialBackendAddress,
  sessionIdValidationError,
  type ConnectField,
} from "./connectForm";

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
  alerts: ProactiveAlert[];
};

const PAGE_SIZE = 20;
const AUTO_REFRESH_MS = assertPollIntervalMs(DEFAULT_SESSION_POLL_MS);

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

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

export default function SessionViewer() {
  const [baseUrl, setBaseUrl] = useState(initialBackendAddress(import.meta.env.VITE_API_BASE_URL));
  const [sessionId, setSessionId] = useState("");
  const [credential, setCredential] = useState("");
  const [client, setClient] = useState<ViewerClient | null>(null);
  const [viewerBearer, setViewerBearer] = useState<string | null>(null);
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState<ApiErrorKind | null>(null);
  const [loading, setLoading] = useState(false);
  const [softRefreshing, setSoftRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState<"frames" | "history" | null>(null);
  const [filter, setFilter] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(false);
  const [liveDataHint, setLiveDataHint] = useState<string | null>(null);
  const [streamPhase, setStreamPhase] = useState<LiveStreamPhase | "disabled">("disabled");
  const [operatorSend, setOperatorSend] = useState<
    ((text: string) => Promise<{ ok: boolean; error?: string }>) | null
  >(null);
  const inFlight = useRef<AbortController | null>(null);
  const loadGeneration = useRef(0);
  const hasDisplayedData = useRef(false);
  useEffect(() => {
    hasDisplayedData.current = data !== null;
  }, [data]);

  const sessionIdError = sessionIdValidationError(sessionId);
  const credentialError = credentialValidationError(credential);
  const formValid =
    normalizeBaseUrl(baseUrl) !== null &&
    isSessionId(sessionId) &&
    isViewerCredential(credential) &&
    !sessionIdError &&
    !credentialError;

  function pasteConnectValue(field: ConnectField, event: ClipboardEvent<HTMLInputElement>) {
    event.preventDefault();
    const values = connectValuesFromPaste(field, event.clipboardData.getData("text"));
    if (values.sessionId !== undefined) setSessionId(values.sessionId);
    if (values.credential !== undefined) setCredential(values.credential);
  }

  const load = useCallback(async (target: ViewerClient, options?: { soft?: boolean }) => {
    const generation = ++loadGeneration.current;
    inFlight.current?.abort();
    const controller = new AbortController();
    inFlight.current = controller;
    const soft = Boolean(options?.soft && hasDisplayedData.current);
    if (soft) {
      setSoftRefreshing(true);
    } else {
      setLoading(true);
    }
    setError(null);
    try {
      const [session, frames, history, capabilities, alerts] = await Promise.all([
        target.getSession(controller.signal),
        target.listFrames(PAGE_SIZE, controller.signal),
        target.listHistory(PAGE_SIZE, controller.signal),
        target.getCapabilities(controller.signal).catch(() => null),
        target.listAlerts(0, controller.signal).catch(() => null),
      ]);
      const health = await target.getHealth(controller.signal).catch(() => null);
      if (generation !== loadGeneration.current) return;
      setData({
        session,
        frames: frames.frames,
        framesCursor: frames.next_cursor,
        history: history.items,
        historyCursor: history.next_cursor,
        capabilities,
        health,
        loadedAt: new Date(),
        alerts: alerts?.alerts ?? [],
      });
    } catch (caught) {
      const kind = caught instanceof ApiError ? caught.kind : "invalid_response";
      if (kind !== "aborted" && generation === loadGeneration.current) {
        setError(kind);
        if (!soft) {
          setData(null);
        }
      }
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null;
      }
      if (generation === loadGeneration.current) {
        setLoading(false);
        setSoftRefreshing(false);
      }
    }
  }, []);

  const onLiveKitSessionEvent = useCallback(
    (event: SessionDataNotification) => {
      if (!client) return;
      setLiveDataHint(
        event.voice
          ? "Mobile voice question detected — refreshing Q&A and frames from the API (notification only)."
          : "Mobile question detected — refreshing Q&A and frames from the API (notification only).",
      );
      void load(client, { soft: true });
    },
    [client, load],
  );

  useEffect(() => () => inFlight.current?.abort(), []);

  // Opt-in polling: only while the session is active and the tab is visible.
  const sessionActive = data?.session.status === "active";
  useEffect(() => {
    if (!client || !autoRefresh || !sessionActive) return;
    const timer = setInterval(() => {
      if (document.visibilityState === "visible" && !inFlight.current) {
        void load(client, { soft: true });
      }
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
      const trimmedCredential = credential.trim();
      loadGeneration.current += 1;
      const next = createViewerClient({ baseUrl, sessionId, credential: trimmedCredential });
      setViewerBearer(trimmedCredential);
      setClient(next);
      setCredential("");
      void load(next);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.kind : "bad_request");
    }
  }

  function disconnect() {
    loadGeneration.current += 1;
    inFlight.current?.abort();
    setClient(null);
    setViewerBearer(null);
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

  const frames = data ? filterFrames(data.frames, filter) : [];
  const history = data ? filterHistory(data.history, filter) : [];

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
          <input
            id="session-id"
            value={sessionId}
            onChange={(e) => setSessionId(e.target.value)}
            onPaste={(e) => pasteConnectValue("sessionId", e)}
            autoComplete="off"
            spellCheck={false}
            aria-invalid={Boolean(sessionIdError)}
            aria-describedby={sessionIdError ? "session-id-hint session-id-error" : "session-id-hint"}
          />
          <p id="session-id-hint" className="hint">A UUID shown by the session owner.</p>
          {sessionIdError && <p id="session-id-error" className="field-error">{sessionIdError}</p>}
          <label htmlFor="viewer-credential">Viewer credential</label>
          <input
            id="viewer-credential"
            type="password"
            value={credential}
            onChange={(e) => setCredential(e.target.value)}
            onPaste={(e) => pasteConnectValue("credential", e)}
            autoComplete="off"
            spellCheck={false}
            aria-invalid={Boolean(credentialError)}
            aria-describedby={credentialError ? "credential-hint credential-error" : "credential-hint"}
          />
          <p id="credential-hint" className="hint">Starts with vs_. Never paste an owner credential here.</p>
          {credentialError && <p id="credential-error" className="field-error">{credentialError}</p>}
          <button type="submit" disabled={!formValid}>Connect</button>
        </form>
        {error && <p role="alert" className="error">{ERROR_TEXT[error]}</p>}
      </section>
    );
  }

  return (
    <section className="panel" aria-labelledby="session-title" aria-busy={loading || softRefreshing}>
      <div className="panel-header">
        <h1 id="session-title">Session</h1>
        <div className="actions">
          <button type="button" onClick={() => void load(client, { soft: Boolean(data) })} disabled={loading}>
            {softRefreshing ? "Refreshing…" : "Refresh"}
          </button>
          <label className="toggle">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              disabled={!sessionActive}
            />
            Auto-refresh every {AUTO_REFRESH_MS / 1000} s (min 5 s)
          </label>
          <button type="button" className="secondary" onClick={disconnect}>Disconnect</button>
        </div>
      </div>
      <p role="status" aria-live="polite" className="muted connection-status">
        {loading
          ? "Loading session data…"
          : softRefreshing
            ? "Refreshing frames and answers…"
            : data
              ? `Connected — viewer session ${data.session.session_id}. Data loaded ${data.loadedAt.toLocaleTimeString()}.`
              : ""}
      </p>
      {error && (
        <p role="alert" className="error">
          {ERROR_TEXT[error]}{" "}
          <button type="button" className="secondary retry-inline" onClick={() => void load(client, { soft: Boolean(data) })}>
            Retry
          </button>
        </p>
      )}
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
          {viewerBearer && normalizeBaseUrl(baseUrl) && (
            <LiveStreamPanel
              apiBase={normalizeBaseUrl(baseUrl)!}
              sessionId={sessionId.trim().toLowerCase()}
              viewerBearer={viewerBearer}
              enabled={
                data.session.status === "active" &&
                data.session.consent.live_stream &&
                Boolean(data.capabilities?.media_streaming_enabled)
              }
              liveKitRole="operator"
              onSessionEvent={onLiveKitSessionEvent}
              onPhaseChange={(p) => setStreamPhase(p)}
              onOperatorSendReady={(send) => setOperatorSend(() => send)}
              client={client}
            />
          )}
          {data.capabilities?.media_streaming_enabled && (
            <OperatorMessagingPanel
              sessionId={sessionId.trim().toLowerCase()}
              streamPhase={streamPhase}
              operatorGrantsAvailable={data.capabilities.media_streaming_enabled}
              onSend={operatorSend ?? undefined}
            />
          )}
          {liveDataHint && (
            <p role="status" className="muted">
              {liveDataHint}
            </p>
          )}
          {data.capabilities?.proactive_alerts_enabled && (
            <AlertsPanel alerts={data.alerts} />
          )}
          {data.session.consent.live_stream && data.capabilities && !data.capabilities.media_streaming_enabled && (
            <p className="muted">
              Live stream consent is on, but the backend has not enabled media streaming (LiveKit env / MEDIA_STREAMING_ENABLED).
            </p>
          )}

          <h2>Assistant capabilities</h2>
          {data.capabilities ? (
            <>
              <dl className="facts">
                <div><dt>Object detection</dt><dd>{describeComponent(data.capabilities.object_detection)}</dd></div>
                <div><dt>Text reading (OCR)</dt><dd>{describeComponent(data.capabilities.ocr)}</dd></div>
                <div><dt>Frame analysis</dt><dd>{data.capabilities.frame_ingestion_enabled ? "Enabled (development)" : "Disabled"}</dd></div>
                <div>
                  <dt>Answers</dt>
                  <dd>
                    {data.capabilities.answer_provider} (
                    {data.capabilities.answer_languages.join(", ")})
                  </dd>
                </div>
                {data.capabilities.answer_language_certification && (
                  <div>
                    <dt>Answer certification</dt>
                    <dd>
                      {Object.entries(data.capabilities.answer_language_certification)
                        .map(([lang, status]) => `${lang}: ${status}`)
                        .join("; ")}
                    </dd>
                  </div>
                )}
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

          <FramesTimeline
            frames={data.frames}
            filtered={frames}
            hasMore={Boolean(data.framesCursor)}
            loadingMore={loadingMore === "frames"}
            onLoadMore={() => void loadMore("frames")}
          />

          <QaHistoryPanel
            items={data.history}
            filtered={history}
            hasMore={Boolean(data.historyCursor)}
            loadingMore={loadingMore === "history"}
            onLoadMore={() => void loadMore("history")}
          />
        </>
      )}
    </section>
  );
}
