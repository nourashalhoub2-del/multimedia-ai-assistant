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
import { Brand, Logo, type ThemeName } from "./console/Brand";
import { SessionCard } from "./console/SessionCard";
import { StatusPanel } from "./console/StatusPanel";
import { SystemTab } from "./console/SystemTab";
import { Tabs } from "./console/Tabs";
import { LiveStreamPanel, type LiveStreamPhase, type OperatorSendResult } from "./LiveStreamPanel";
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
import { liveOffReason, pickNewerObservation } from "../panels/dashboardView";
import { connectionChip, ERROR_TEXT, updatedAgo } from "../panels/consoleView";
import type { SessionDataNotification } from "../livekit/sessionEvents";
import {
  connectValuesFromPaste,
  credentialValidationError,
  initialBackendAddress,
  sessionIdValidationError,
  validatedCombinedValues,
  type ConnectField,
} from "./connectForm";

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

type TabId = "timeline" | "qa" | "warnings" | "search" | "system";

function initialTheme(): ThemeName {
  try {
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  } catch {
    return "light";
  }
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
  const [theme, setTheme] = useState<ThemeName>(initialTheme);
  const [largeText, setLargeText] = useState(false);
  const [tab, setTab] = useState<TabId>("timeline");
  const [now, setNow] = useState(() => new Date());
  const [operatorSend, setOperatorSend] = useState<
    ((text: string) => Promise<OperatorSendResult>) | null
  >(null);
  const inFlight = useRef<AbortController | null>(null);
  const loadGeneration = useRef(0);
  const hasDisplayedData = useRef(false);
  useEffect(() => {
    hasDisplayedData.current = data !== null;
  }, [data]);

  // Theme and text size apply to the whole page (kept in memory only).
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.dataset.size = largeText ? "large" : "normal";
  }, [theme, largeText]);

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

  // "Updated x s ago" ticks once a second while data is shown.
  const hasData = data !== null;
  useEffect(() => {
    if (!hasData) return;
    const timer = setInterval(() => setNow(new Date()), 1_000);
    return () => clearInterval(timer);
  }, [hasData]);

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
    setStreamPhase("disabled");
    setTab("timeline");
  }

  const onTimelineAuthError = useCallback((kind: ApiErrorKind) => {
    setError(kind);
    setData(null); // credential expired/revoked: stop showing session data
    setLatest(null);
  }, []);

  const chip = connectionChip({
    connected: client !== null,
    loading,
    hasError: error !== null,
    session: data?.session ?? null,
    streamPhase,
  });
  const statusPill = (
    <span className={`pill pill-${chip.tone}`} role="status" aria-live="polite">
      <span className="dot" aria-hidden="true" />
      {chip.label}
    </span>
  );
  const displayToggles = (
    <>
      <button type="button" className="ghost" aria-pressed={theme === "dark"}
        onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}>
        {theme === "dark" ? "☀ Light" : "☾ Dark"}
      </button>
      <button type="button" className="ghost" aria-pressed={largeText} onClick={() => setLargeText((v) => !v)}>
        {largeText ? "Normal text" : "Large text"}
      </button>
    </>
  );

  if (!client) {
    return (
      <>
        <header className="topbar">
          <div className="topbar-inner">
            <Brand theme={theme} />
            {statusPill}
            <span className="topbar-actions">{displayToggles}</span>
          </div>
        </header>
        <main className="page" id="main-content" tabIndex={-1}>
          <section className="card connect-card" aria-labelledby="connect-title">
            <div className="connect-hero">
              <Logo theme={theme} />
              <div>
                <h1 id="connect-title">Connect to a session</h1>
                <p className="note">Scan the QR code shown on the phone, or paste the session details.</p>
              </div>
            </div>
            <p className="note" title="The viewer credential is kept in this tab's memory only and is never saved or logged.">
              Read-only · the credential stays in this tab&apos;s memory only
            </p>
            <form className="connect-form" onSubmit={connect} noValidate>
              <button type="button" className="ghost" onClick={() => setScanningQr(true)}>
                ⌗ Scan QR code from the phone
              </button>
              {scanningQr && (
                <QrScanner onScan={acceptCombined} onClose={() => setScanningQr(false)} />
              )}
              <label htmlFor="paste-both">Or paste both (session ID and credential)</label>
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
                placeholder="Paste what the phone shared"
              />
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
  const imagesEnabled = Boolean(sessionActive && data?.session.consent.camera && data?.session.consent.image_storage === true);
  const alertsEnabled = Boolean(caps?.proactive_alerts_enabled);
  const warningCount = data?.alerts.length ?? 0;

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <Brand theme={theme} />
          {statusPill}
          {data && (
            <span className="topbar-meta" title={liveDataHint ?? undefined}>
              {softRefreshing ? "Refreshing…" : updatedAgo(data.loadedAt, now)}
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
              Auto-refresh
            </label>
            <button type="button" className="ghost" onClick={() => void load(client, { soft: Boolean(data) })} disabled={loading}>
              ↻ Refresh
            </button>
            {displayToggles}
            <button type="button" className="stop" onClick={disconnect}>Disconnect</button>
          </span>
        </div>
      </header>

      <main className="page" id="main-content" tabIndex={-1} aria-busy={loading || softRefreshing}>
        <h1 className="visually-hidden">ViewSense helper console</h1>
        {error && (
          <div role="alert" className="error">
            <span>{ERROR_TEXT[error]}</span>
            <button type="button" className="ghost" onClick={() => void load(client, { soft: Boolean(data) })}>
              Retry
            </button>
          </div>
        )}
        {!data && loading && (
          <div className="card state-box" role="status">
            <strong>Connecting to the session…</strong>
            <span>Loading the session, answers and warnings from the backend.</span>
          </div>
        )}
        {data && (
          <>
            <div className="console-grid">
              <div className="side-stack">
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
                      <h2 id="live-stream-title">Live camera</h2>
                      <p className="pill">Off</p>
                    </div>
                    <div className="live-off">
                      <p><strong>{offReason ?? "Live video off"}</strong><br />
                        <span className="note">Answers, warnings and the timeline still update below.</span></p>
                    </div>
                  </section>
                )}
              </div>
              <div className="side-stack">
                <StatusPanel observation={latest} alerts={data.alerts} alertsEnabled={alertsEnabled} />
                {caps?.media_streaming_enabled ? (
                  <OperatorMessagingPanel
                    sessionId={normalizedSessionId}
                    streamPhase={offReason ? "disabled" : streamPhase}
                    operatorGrantsAvailable={caps.media_streaming_enabled}
                    onSend={operatorSend ?? undefined}
                  />
                ) : (
                  <section className="card" aria-labelledby="operator-messaging-title">
                    <h2 id="operator-messaging-title">Message the user</h2>
                    <p className="note">Messaging needs the live video, which is off on this backend.</p>
                  </section>
                )}
                <SessionCard session={data.session} />
              </div>
            </div>

            <Tabs
              label="Session details"
              active={tab}
              onChange={(id) => setTab(id as TabId)}
              tabs={[
                {
                  id: "timeline",
                  label: "Timeline",
                  content: (
                    <EvidenceTimeline client={client} refreshToken={data.loadedAt.getTime()} onAuthError={onTimelineAuthError}
                      imagesEnabled={imagesEnabled} sessionExpiresAt={data.session.expires_at} />
                  ),
                },
                {
                  id: "qa",
                  label: "Questions & answers",
                  badge: data.history.length,
                  content: (
                    <QaHistoryPanel
                      items={data.history}
                      filtered={filterHistory(data.history, filter)}
                      hasMore={Boolean(data.historyCursor)}
                      loadingMore={loadingMore === "history"}
                      onLoadMore={() => void loadMore("history")}
                      search={
                        <>
                          <label htmlFor="evidence-filter" className="visually-hidden">Search questions and answers</label>
                          <input
                            id="evidence-filter"
                            className="search-input"
                            type="search"
                            value={filter}
                            onChange={(e) => setFilter(e.target.value)}
                            placeholder="Search questions and answers"
                            autoComplete="off"
                          />
                        </>
                      }
                    />
                  ),
                },
                {
                  id: "warnings",
                  label: "Warnings",
                  badge: warningCount,
                  content: alertsEnabled
                    ? <AlertsPanel alerts={data.alerts} />
                    : <p className="empty">Automatic warnings are off on this backend.</p>,
                },
                {
                  id: "search",
                  label: "Search by meaning",
                  content: (
                    <SemanticFrameSearch client={client} onAuthError={onTimelineAuthError}
                      imagesEnabled={imagesEnabled} sessionExpiresAt={data.session.expires_at} />
                  ),
                },
                {
                  id: "system",
                  label: "System",
                  content: (
                    <SystemTab caps={caps} health={data.health} streamPhase={offReason ? "disabled" : streamPhase}>
                      <details className="advanced">
                        <summary>Recent frame summaries ({data.frames.length})</summary>
                        <FramesTimeline
                          frames={data.frames}
                          filtered={filterFrames(data.frames, filter)}
                          hasMore={Boolean(data.framesCursor)}
                          loadingMore={loadingMore === "frames"}
                          onLoadMore={() => void loadMore("frames")}
                        />
                      </details>
                    </SystemTab>
                  ),
                },
              ]}
            />
          </>
        )}
      </main>
    </>
  );
}
