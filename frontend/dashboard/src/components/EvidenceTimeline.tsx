import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type ApiErrorKind, type Observation, type ViewerClient } from "../api/client";
import { analysisStepNote, groupTimelineRows, mergeObservations, retainTimelineRowKeys, storedTimelineItems, type TimelineRow, rowTitle, shortTime } from "../panels/dashboardView";
import { qualityChips, readableLines } from "../panels/consoleView";
import { type StoredImageState } from "../panels/storedImage";
import StoredObservationImage from "./StoredObservationImage";

/**
 * Evidence timeline over GET /sessions/{id}/observations (full-session search).
 * Server-side filters (object labels, recognised text), newest/oldest order,
 * cursor paging and request cancellation. Consecutive identical rows are
 * grouped ("No objects (×N)"). When a step did not run it says so instead of
 * "nothing detected".
 */

/** Kept for callers/tests: the plain text of a step note. */
export function analysisStepText(run: Observation["detection"], kind: "Objects" | "Text"): string | null {
  return analysisStepNote(run, kind)?.text ?? null;
}

/** Short tag for an enhanced frame, e.g. "enhanced: clahe+gamma"; null when the original was analysed. */
export function enhancementTag(observation: Pick<Observation, "enhancement">): string | null {
  const value = observation.enhancement?.trim();
  return value ? `enhanced: ${value}` : null;
}

export function ObservationImages({ observations, client, imagesEnabled, sessionExpiresAt, onAuthError, onImageStatus }: {
  onImageStatus?: (id: string, capturedAt: string, status: StoredImageState["status"]) => void;
  observations: Observation[]; client: ViewerClient; imagesEnabled: boolean;
  sessionExpiresAt: string; onAuthError: (kind: ApiErrorKind) => void;
}) {
  const [statuses, setStatuses] = useState<Record<string, StoredImageState["status"]>>({});
  const reportStatus = useCallback((id: string, captured: string, status: StoredImageState["status"]) => {
    const key = id + ":" + captured;
    setStatuses(previous => previous[key] === status ? previous : { ...previous, [key]: status });
    onImageStatus?.(id, captured, status);
  }, [onImageStatus]);
  const selected = observations.filter(o => imagesEnabled && o.has_stored_image);
  const states = selected.map(o => statuses[o.observation_id + ":" + o.captured_at] ?? "loading");
  const fallback = states.includes("unauthorized") ? "Image access denied"
    : states.includes("loading") || states.includes("refreshing") ? "Checking image…"
    : states.includes("expired") ? "Image expired" : "Image unavailable";
  if (selected.length === 0) {
    // No stored photo: a small neutral icon, the wording only for screen readers.
    return <span className="thumb-placeholder" title={imagesEnabled ? "No photo stored for this frame" : "Photos are not kept for this session"}>
      <span aria-hidden="true">📷</span><span className="visually-hidden">{imagesEnabled ? fallback : "No photo kept"}</span>
    </span>;
  }
  return <div className="stored-image-group">
    <span role="status" className="stored-image-placeholder group-image-placeholder">{states.every(st => st === "available") ? "" : fallback}</span>
    {selected.map(observation =>
      <StoredObservationImage hideUnavailable key={observation.observation_id + ":" + observation.captured_at}
        client={client} observation={observation} enabled={imagesEnabled}
        sessionExpiresAt={sessionExpiresAt} onAuthError={onAuthError} onStatus={reportStatus} />)}
  </div>;
}

type State = { items: Observation[]; cursor: string | null; rows: TimelineRow[] };

export default function EvidenceTimeline({
  client,
  refreshToken,
  onAuthError,
  imagesEnabled = false,
  sessionExpiresAt = "",
}: {
  client: ViewerClient;
  refreshToken: number;
  onAuthError: (kind: ApiErrorKind) => void;
  imagesEnabled?: boolean;
  sessionExpiresAt?: string;
}) {
  const [labelsInput, setLabelsInput] = useState("");
  const [textInput, setTextInput] = useState("");
  const [storedOnly, setStoredOnly] = useState(false);
  const [order, setOrder] = useState<"desc" | "asc">("desc");
  const [applied, setApplied] = useState({ labels: [] as string[], text: "", stored_images_only: false, order: "desc" as "desc" | "asc" });
  const [state, setState] = useState<State | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiErrorKind | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const inFlight = useRef<AbortController | null>(null);
  const rejectedDuringRequest = useRef(new Set<string>());

  const onImageStatus = useCallback((id: string, capturedAt: string, status: StoredImageState["status"]) => {
    if (!applied.stored_images_only || !["unavailable", "expired", "unauthorized"].includes(status)) return;
    rejectedDuringRequest.current.add(id + ":" + capturedAt);
    setState(previous => {
      if (!previous) return previous;
      const items = previous.items.filter(o => o.observation_id !== id || o.captured_at !== capturedAt);
      if (items.length === previous.items.length) return previous;
      return { ...previous, items, rows: retainTimelineRowKeys(previous.rows, groupTimelineRows(items)) };
    });
  }, [applied.stored_images_only]);

  const fetchPage = useCallback(
    async (cursor: string | null) => {
      inFlight.current?.abort();
      const controller = new AbortController();
      inFlight.current = controller;
      rejectedDuringRequest.current = new Set();
      setLoading(true);
      setError(null);
      try {
        const page = await client.listObservations(
          { labels: applied.labels, text: applied.text, order: applied.order, stored_images_only: applied.stored_images_only, cursor, limit: 20 },
          controller.signal,
        );
        if (controller.signal.aborted || inFlight.current !== controller) return;
        setUnsupported(false);
        setState(prev => {
          const merged = mergeObservations(cursor && prev ? prev.items : [], page.observations);
          const items = applied.stored_images_only ? storedTimelineItems(merged, imagesEnabled, sessionExpiresAt, Date.now(), rejectedDuringRequest.current) : merged;
          return { items, cursor: page.next_cursor, rows: retainTimelineRowKeys(prev?.rows ?? [], groupTimelineRows(items)) };
        });
      } catch (caught) {
        if (controller.signal.aborted || inFlight.current !== controller) return;
        const kind = caught instanceof ApiError ? caught.kind : "invalid_response";
        if (kind === "aborted") return;
        if (kind === "not_found") {
          setUnsupported(true); // older backend without the observations endpoint
          setState(null);
          return;
        }
        if (kind === "unauthorized" || kind === "forbidden") onAuthError(kind);
        setError(kind);
        setState(null);
      } finally {
        if (inFlight.current === controller) {
          inFlight.current = null;
          setLoading(false);
        }
      }
    },
    [client, applied, onAuthError, imagesEnabled, sessionExpiresAt],
  );

  useEffect(() => {
    void fetchPage(null);
  }, [fetchPage, refreshToken]);

  useEffect(() => () => inFlight.current?.abort(), []);

  useEffect(() => {
    if (applied.stored_images_only && !imagesEnabled) {
      setState(previous => previous ? { ...previous, items: [], rows: [], cursor: null } : previous);
    }
  }, [applied.stored_images_only, imagesEnabled]);

  function apply(event: FormEvent) {
    event.preventDefault();
    const labels = labelsInput.split(",").map((l) => l.trim().toLowerCase()).filter(Boolean).slice(0, 10);
    setApplied({ labels, text: textInput.trim().slice(0, 100), stored_images_only: storedOnly, order });
  }

  function clear() {
    setLabelsInput("");
    setTextInput("");
    setOrder("desc");
    setStoredOnly(false);
    setApplied({ labels: [], text: "", stored_images_only: false, order: "desc" });
  }

  const filtered = applied.labels.length > 0 || applied.text !== "" || applied.stored_images_only;
  const rows = state?.rows ?? [];

  return (
    <section aria-labelledby="timeline-title" aria-busy={loading}>
      <div className="card-head">
        <h2 id="timeline-title">What the camera saw</h2>
        <p role="status" aria-live="polite" className="count">
          {loading ? "Loading…" : state ? `${state.items.length}${filtered ? " matching" : ""}` : ""}
        </p>
      </div>
      {unsupported ? (
        <p className="empty">Not supported by this backend.</p>
      ) : (
        <>
          <form className="search-row" onSubmit={apply}>
            <label className="visually-hidden" htmlFor="timeline-labels">Objects</label>
            <input id="timeline-labels" value={labelsInput} onChange={(e) => setLabelsInput(e.target.value)}
                   placeholder="Objects: door, chair" title="Comma-separated object labels"
                   autoComplete="off" maxLength={300} />
            <label className="visually-hidden" htmlFor="timeline-text">Text</label>
            <input id="timeline-text" value={textInput} onChange={(e) => setTextInput(e.target.value)}
                   placeholder="Text: EXIT" title="Recognised text contains" autoComplete="off" maxLength={100} dir="auto" />
            <label className="visually-hidden" htmlFor="timeline-order">Order</label>
            <select id="timeline-order" value={order} onChange={(e) => setOrder(e.target.value as "desc" | "asc")}>
              <option value="desc">Newest first</option>
              <option value="asc">Oldest first</option>
            </select>
            <label className="stored-only-filter"><input type="checkbox" checked={storedOnly}
              onChange={e => setStoredOnly(e.target.checked)} /> Stored images only</label>
            <button type="submit" disabled={loading}>Search</button>
            <button type="button" className="ghost" onClick={clear} disabled={loading || (!filtered && !storedOnly && order === "desc")}>
              Clear
            </button>
          </form>
          {error && <p role="alert" className="error">Could not load the timeline ({error.replaceAll("_", " ")}).</p>}
          {!state && loading && <p className="empty">Loading frames…</p>}
          {state && state.items.length === 0 && (
            <p className="empty">{filtered ? "No frames match these filters." : "Nothing recorded yet. Frames appear here while the phone streams."}</p>
          )}
          {rows.length > 0 && (
            <ol className="rows">
              {rows.map((row) => {
                const first = row.observations[0];
                const last = row.observations[row.observations.length - 1];
                const s = row.summary;
                const detector = first.detection?.model_version
                  ? `Detector: ${first.detection.provider} ${first.detection.model_version}`
                  : undefined;
                const text = readableLines(row.observations.flatMap((o) => o.ocr_lines));
                const objects = first.detections.length ? s.objects.split(", ") : [];
                return (
                  <li key={row.key} className={row.observations.length > 1 ? "frame-card row grouped" : "frame-card row"} title={detector}>
                    <span className="frame-media">
                      <ObservationImages observations={row.observations} client={client}
                        imagesEnabled={imagesEnabled} sessionExpiresAt={sessionExpiresAt} onAuthError={onAuthError} onImageStatus={onImageStatus} />
                    </span>
                    <div className="frame-body">
                      <div className="frame-head">
                        <time dateTime={first.captured_at}>
                          {shortTime(first.captured_at)}
                          {row.observations.length > 1 && <> – {shortTime(last.captured_at)}</>}
                        </time>
                        {row.observations.length > 1 && <span className="chip">{row.observations.length} similar frames</span>}
                        {enhancementTag(first) && (
                          <span className="chip enhance-tag" title="Brightness/contrast or sharpness was adjusted on the copy used for reading. The original frame is unchanged.">enhanced</span>
                        )}
                        {qualityChips(first.quality_issues).map((q) => <span key={q} className="chip chip-quality">{q}</span>)}
                      </div>
                      {objects.length ? (
                        <div className="chips">{objects.map((label) => <span key={label} className="chip chip-object">{label}</span>)}</div>
                      ) : (
                        <span className="row-main">{rowTitle(row)}</span>
                      )}
                      {text.length ? (
                        <span className="row-text">
                          {text.map((t) => <q key={t} dir="auto" className="ocr-snippet">{t}</q>)}
                        </span>
                      ) : (
                        <span className="note">No readable text</span>
                      )}
                      {s.notes.map((n) => (
                        <span key={n.text} className={n.tone === "error" ? "note note-error" : "note"}>{n.text}</span>
                      ))}
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
          {state?.cursor && (
            <button type="button" className="ghost" onClick={() => void fetchPage(state.cursor)} disabled={loading}>
              {loading ? "Loading…" : "Load more"}
            </button>
          )}
        </>
      )}
    </section>
  );
}
