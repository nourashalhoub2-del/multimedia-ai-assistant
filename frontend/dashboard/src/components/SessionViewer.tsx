import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ClipboardEvent,
  type FormEvent,
  type ReactNode,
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
  type Observation,
  type Session,
  type ViewerClient,
  type Health,
  type ProactiveAlert,
} from "../api/client";
import { AlertsPanel } from "./AlertsPanel";
import EvidenceTimeline from "./EvidenceTimeline";
import { FramesTimeline } from "./FramesTimeline";
import { LatestPanel } from "./LatestPanel";
import { LiveStreamPanel, type LiveStreamPhase } from "./LiveStreamPanel";
import { OperatorMessagingPanel } from "./OperatorMessagingPanel";
import { QaHistoryPanel } from "./QaHistoryPanel";
import { SemanticFrameSearch } from "./SemanticFrameSearch";
import { QrScanner } from "./QrScanner";
import {
  assertPollIntervalMs,
  DEFAULT_SESSION_POLL_MS,
  filterFrames,
  filterHistory,
} from "../panels/sessionData";
import {
  connectionStatus,
  liveOffReason,
  metricLines,
  pickNewerObservation,
  shortTime,
} from "../panels/dashboardView";
import type { SessionDataNotification } from "../livekit/sessionEvents";
import {
  connectValuesFromPaste,
  credentialValidationError,
  initialBackendAddress,
  sessionIdValidationError,
  validatedCombinedValues,
  type ConnectField,
} from "./connectForm";

const ERROR_TEXT: Record<ApiErrorKind, string> = {
  unauthorized: "Credential invalid, expired or revoked. Ask for a new one.",
  forbidden: "This credential cannot view this session.",
  not_found: "Session not found.",
  rate_limited: "Too many requests. Wait, then retry.",
  unavailable: "Backend unavailable.",
  invalid_response: "Unexpected backend response. Nothing shown.",
  network: "Backend unreachable. Check address and network.",
  timeout: "Backend timed out.",
  aborted: "Request cancelled.",
  bad_request: "Check backend address, session ID and credential.",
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
  not_configured: "Off",
  not_loaded: "Not loaded",
  loading: "Loading",
  ready: "Ready",
  unavailable: "Unavailable",
};

function describeComponent(component: ComponentState | undefined): string {
  if (!component) return "—";
  if (component.state === "not_configured") return STATE_TEXT.not_configured;
  const reason = component.reason ? ` (${component.reason.replaceAll("_", " ")})` : "";
  return `${STATE_TEXT[component.state]} · ${component.provider}${reason}`;
}

function Brand() {
  return (
    <span className="brand">
      <span className="brand-mark" aria-hidden="true" />
      ViewSense
    </span>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

export default function SessionViewer() {
  const [baseUrl, setBaseUrl] = useState(initialBackendAddress(import.meta.env.VITE_API_BASE_URL));
  const [sessionId, setSessionId] = useState("");
  const [credential, setCredential] = useState("");
  const [combined, setCombined] = useState("");
  const [scanningQr, setScanningQr] = useState(false);
  const [client, setClient] = useState<ViewerClient | null>(null);
  const [viewerBearer, setViewerBearer] = useState<string | null>(null);
  const [data, setData] = useState<Loaded | null>(null);
  const [latest, setLatest] = useState<Observation | null>(null);
  const [error, setError] = useState<ApiErrorKind | null>(null);
  const [loading, setLoading] = useState(false);
  const [softRefreshing, setSoftRefreshing] = useState(false);
  const [loadingMore, setLoadingMore] = useState<"frames" | "history" | null>(null);
  const [filter, setFilter] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(true);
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

  const acceptCombined = useCallback((text: string) => {
    const values = validatedCombinedValues(text);
    if (!values?.sessionId || !values.credential) return false;
    setSessionId(values.sessionId);
    setCredential(values.credential);
    setCombined("");
    setScanningQr(false);
    return true;
  }, []);

  function pasteBoth(event: ClipboardEvent<HTMLInputElement>) {
    event.preventDefault();
    const text = event.clipboardData.getData("text");
    if (!acceptCombined(text)) setCombined(text);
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
      const [session, frames, history, capabilities, newest, alerts] = await Promise.all([
        target.getSession(controller.signal),
        target.listFrames(PAGE_SIZE, controller.signal),
        target.listHistory(PAGE_SIZE, controller.signal),
        target.getCapabilities(controller.signal).catch(() => null),
        target
          .listObservations({ order: "desc", limit: 1 }, controller.signal)
          .then((page) => page.observations[0] ?? null)
          .catch(() => null),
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
      setLatest((current) => pickNewerObservation(current, newest));
    } catch (caught) {
      const kind = caught instanceof ApiError ? caught.kind : "invalid_response";
      if (kind !== "aborted" && generation === loadGeneration.current) {
        setError(kind);
        if (!soft) {
          setData(null);
          setLatest(null);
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
      setLiveDataHint(event.voice ? "New voice question" : "New question");
      void load(client, { soft: true });
    },
    [client, load],
  );

  const onLatestObservation = useCallback((observation: Observation | null) => {
    setLatest((current) => pickNewerObservation(current, observation));
  }, []);

  useEffect(() => () => inFlight.current?.abort(), []);

  // Polling (default on, every 5 s): only while the session is active and the tab is visible.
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
      if (errorKind === "unauthorized" || errorKind === "forbidden") {
        setData(null);
        setLatest(null);
      }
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
      setScanningQr(false);
      setCredential("");
      setAutoRefresh(true);
      void load(next);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.kind : "bad_request");
    }
  }

  function disconnect() {
    setScanningQr(false);
    setCombined("");
    loadGeneration.current += 1;
    inFlight.current?.abort();
    setClient(null);
    setViewerBearer(null);
    setData(null);
    setLatest(null);
    setError(null);
    setCredential("");
    setAutoRefresh(true);
    setFilter("");
    setLiveDataHint(null);
  }

  const onTimelineAuthError = useCallback((kind: ApiErrorKind) => {
    setError(kind);
    setData(null); // credential expired/revoked: stop showing session data
    setLatest(null);
  }, []);

  const status = connectionStatus({ connected: client !== null, session: data?.session ?? null, hasError: error !== null });
  const statusPill = (
    <span className={`pill pill-${status.tone}`} role="status" aria-live="polite">
      <span className="dot" aria-hidden="true" />
      {loading ? "Loading…" : status.label}
    </span>
  );

  if (!client) {
    return (
      <>
        <header className="topbar">
          <div className="topbar-inner">
            <Brand />
            {statusPill}
          </div>
        </header>
        <main className="page" id="main-content" tabIndex={-1}>
          <section className="card connect-card" aria-labelledby="connect-title">
            <h1 id="connect-title">View a session</h1>
            <p className="note" title="Ask the phone user to share a viewer credential. It is kept in this tab's memory only and never saved or logged.">
              Read-only · credential kept in memory only
            </p>
            <form className="connect-form" onSubmit={connect} noValidate>
              <label htmlFor="api-base">Backend</label>
              <input id="api-base" type="url" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} autoComplete="off" spellCheck={false} />
              <label htmlFor="paste-both">Paste both</label>
              <input
                id="paste-both"
                type="password"
                value={combined}
                onChange={(event) => {
                  const value = event.target.value;
                  if (!acceptCombined(value)) setCombined(value);
                }}
                onPaste={pasteBoth}
                autoComplete="off"
                spellCheck={false}
                placeholder="Session ID and viewer credential"
              />
              <button type="button" className="ghost" onClick={() => setScanningQr(true)}>
                Scan QR
              </button>
              {scanningQr && (
                <QrScanner onScan={acceptCombined} onClose={() => setScanningQr(false)} />
              )}
              <label htmlFor="session-id">Session ID</label>
              <input
                id="session-id"
                value={sessionId}
                onChange={(e) => setSessionId(e.target.value)}
                onPaste={(e) => pasteConnectValue("sessionId", e)}
                autoComplete="off"
                spellCheck={false}
                placeholder="UUID from the phone"
                aria-invalid={Boolean(sessionIdError)}
                aria-describedby={sessionIdError ? "session-id-error" : undefined}
              />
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
                placeholder="vs_…"
                aria-invalid={Boolean(credentialError)}
                aria-describedby={credentialError ? "credential-hint credential-error" : "credential-hint"}
              />
              <p id="credential-hint" className="note">Viewer credential only — never an owner credential.</p>
              {credentialError && <p id="credential-error" className="field-error">{credentialError}</p>}
              <button type="submit" disabled={!formValid}>Connect</button>
            </form>
            {error && <p role="alert" className="error">{ERROR_TEXT[error]}</p>}
          </section>
        </main>
      </>
    );
  }

  const apiBase = normalizeBaseUrl(baseUrl);
  const normalizedSessionId = sessionId.trim().toLowerCase();
  const offReason = data ? liveOffReason(data.session, data.capabilities) : null;
  const caps = data?.capabilities ?? null;
  const metrics = [
    ...metricLines(caps?.vision_metrics ?? null),
    ...metricLines(caps?.livekit ?? null, "livekit › "),
  ];

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <Brand />
          {statusPill}
          {data && (
            <span className="topbar-meta" title={`Session ${data.session.session_id}`}>
              Expires {shortTime(data.session.expires_at)}
            </span>
          )}
          {data && (
            <span className="topbar-meta" title={liveDataHint ?? undefined}>
              {softRefreshing ? "Refreshing…" : `Updated ${data.loadedAt.toLocaleTimeString()}`}
            </span>
          )}
          <span className="topbar-actions">
            <label className="toggle" title="Refresh every 5 s while the session is active and this tab is visible">
              <input
                type="checkbox"
                checked={autoRefresh}
                onChange={(e) => setAutoRefresh(e.target.checked)}
                disabled={!sessionActive}
              />
              Auto {AUTO_REFRESH_MS / 1000} s
            </label>
            <button type="button" className="ghost" onClick={() => void load(client, { soft: Boolean(data) })} disabled={loading}>
              Refresh
            </button>
            <button type="button" className="stop" onClick={disconnect}>Disconnect</button>
          </span>
        </div>
      </header>

      <main className="page" id="main-content" tabIndex={-1} aria-busy={loading || softRefreshing}>
        <h1 className="visually-hidden">Session viewer</h1>
        {error && (
          <p role="alert" className="error">
            {ERROR_TEXT[error]}{" "}
            <button type="button" className="ghost" onClick={() => void load(client, { soft: Boolean(data) })}>
              Retry
            </button>
          </p>
        )}
        {data && (
          <>
            <div className="monitor">
              {viewerBearer && apiBase && !offReason ? (
                <LiveStreamPanel
                  apiBase={apiBase}
                  sessionId={normalizedSessionId}
                  viewerBearer={viewerBearer}
                  enabled
                  liveKitRole="operator"
                  onSessionEvent={onLiveKitSessionEvent}
                  onPhaseChange={(p) => setStreamPhase(p)}
                  onOperatorSendReady={(send) => setOperatorSend(() => send)}
                  onLatestObservation={onLatestObservation}
                  client={client}
                />
              ) : (
                <section className="live-panel" aria-labelledby="live-stream-title">
                  <div className="card-head">
                    <h2 id="live-stream-title">Live monitor</h2>
                    <p className="pill">Off</p>
                  </div>
                  <div className="live-video-shell">
                    <p className="live-video-placeholder">{offReason ?? "Live video off"}</p>
                  </div>
                </section>
              )}
              <LatestPanel observation={latest} />
            </div>
            {data.capabilities?.proactive_alerts_enabled && (
              <AlertsPanel alerts={data.alerts} />
            )}

            <QaHistoryPanel
              items={data.history}
              filtered={filterHistory(data.history, filter)}
              hasMore={Boolean(data.historyCursor)}
              loadingMore={loadingMore === "history"}
              onLoadMore={() => void loadMore("history")}
              search={
                <>
                  <label htmlFor="evidence-filter" className="visually-hidden">Search answers</label>
                  <input
                    id="evidence-filter"
                    className="search-input"
                    type="search"
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                    placeholder="Search"
                    title="Filters loaded answers and evidence frames"
                    autoComplete="off"
                  />
                </>
              }
            />

            <EvidenceTimeline client={client} refreshToken={data.loadedAt.getTime()} onAuthError={onTimelineAuthError}
              imagesEnabled={sessionActive && data.session.consent.camera && data.session.consent.image_storage === true}
              sessionExpiresAt={data.session.expires_at} />

            <SemanticFrameSearch client={client} onAuthError={onTimelineAuthError}
              imagesEnabled={sessionActive && data.session.consent.camera && data.session.consent.image_storage === true}
              sessionExpiresAt={data.session.expires_at} />

            <details className="card advanced">
              <summary>Advanced</summary>
              <div className="advanced-body">
                <section aria-labelledby="caps-title">
                  <h3 id="caps-title">Capabilities</h3>
                  {caps ? (
                    <dl className="facts">
                      <Fact label="Objects">{describeComponent(caps.object_detection)}</Fact>
                      <Fact label="Text (OCR)">{describeComponent(caps.ocr)}</Fact>
                      <Fact label="Speech-to-text">{describeComponent(caps.speech_to_text)}</Fact>
                      <Fact label="Text-to-speech">{describeComponent(caps.text_to_speech)}</Fact>
                      <Fact label="Frame analysis">{caps.frame_ingestion_enabled ? "On (development)" : "Off"}</Fact>
                      <Fact label="Streaming">{caps.media_streaming_enabled ? "On" : "Off"}</Fact>
                      <Fact label="Answers">{caps.answer_provider} ({caps.answer_languages.join(", ")})</Fact>
                      {caps.vision_language_model && (
                        <Fact label="Vision language model">
                          {describeComponent(caps.vision_language_model)}
                          {caps.generation_worker_busy ? " — request in progress" : " — idle"}
                        </Fact>
                      )}
                      {caps.answer_language_certification && (
                        <Fact label="Certification">
                          {Object.entries(caps.answer_language_certification)
                            .map(([lang, s]) => `${lang}: ${s}`)
                            .join("; ")}
                        </Fact>
                      )}
                    </dl>
                  ) : (
                    <p className="empty">Not available.</p>
                  )}
                  {caps?.note && <p className="note">{caps.note}</p>}
                </section>

                <section aria-labelledby="backend-title">
                  <h3 id="backend-title">Session &amp; backend</h3>
                  <dl className="facts">
                    <Fact label="Session">{data.session.session_id}</Fact>
                    <Fact label="Status">{data.session.status}</Fact>
                    <Fact label="Camera consent">{data.session.consent.camera ? "Given" : "Not given"}</Fact>
                    <Fact label="Live-stream consent">{data.session.consent.live_stream ? "Given" : "Not given"}</Fact>
                    <Fact label="Media stored">No (not supported)</Fact>
                    <Fact label="Backend">
                      {data.health
                        ? `${data.health.service} ${data.health.version} (${data.health.environment})`
                        : "Health check failed"}
                    </Fact>
                  </dl>
                </section>

                {caps?.media_streaming_enabled && (
                  <OperatorMessagingPanel
                    sessionId={normalizedSessionId}
                    streamPhase={offReason ? "disabled" : streamPhase}
                    operatorGrantsAvailable={caps.media_streaming_enabled}
                    onSend={operatorSend ?? undefined}
                  />
                )}

                <FramesTimeline
                  frames={data.frames}
                  filtered={filterFrames(data.frames, filter)}
                  hasMore={Boolean(data.framesCursor)}
                  loadingMore={loadingMore === "frames"}
                  onLoadMore={() => void loadMore("frames")}
                />

                <section aria-labelledby="metrics-title">
                  <h3 id="metrics-title">Metrics</h3>
                  {metrics.length ? (
                    <ul className="metric-list">
                      {metrics.map((line) => <li key={line}>{line}</li>)}
                    </ul>
                  ) : (
                    <p className="empty">None reported.</p>
                  )}
                </section>
              </div>
            </details>
          </>
        )}
      </main>
    </>
  );
}
