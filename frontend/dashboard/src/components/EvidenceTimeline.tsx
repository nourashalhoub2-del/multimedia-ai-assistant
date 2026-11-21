import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type ApiErrorKind, type Observation, type ViewerClient } from "../api/client";
import { analysisStepNote, groupTimelineRows, rowTitle, shortTime } from "../panels/dashboardView";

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

type State = { items: Observation[]; cursor: string | null };

export default function EvidenceTimeline({
  client,
  refreshToken,
  onAuthError,
}: {
  client: ViewerClient;
  refreshToken: number;
  onAuthError: (kind: ApiErrorKind) => void;
}) {
  const [labelsInput, setLabelsInput] = useState("");
  const [textInput, setTextInput] = useState("");
  const [order, setOrder] = useState<"desc" | "asc">("desc");
  const [applied, setApplied] = useState({ labels: [] as string[], text: "", order: "desc" as "desc" | "asc" });
  const [state, setState] = useState<State | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ApiErrorKind | null>(null);
  const [unsupported, setUnsupported] = useState(false);
  const inFlight = useRef<AbortController | null>(null);

  const fetchPage = useCallback(
    async (cursor: string | null) => {
      inFlight.current?.abort();
      const controller = new AbortController();
      inFlight.current = controller;
      setLoading(true);
      setError(null);
      try {
        const page = await client.listObservations(
          { labels: applied.labels, text: applied.text, order: applied.order, cursor, limit: 20 },
          controller.signal,
        );
        setUnsupported(false);
        setState((prev) => ({
          items: cursor && prev ? [...prev.items, ...page.observations] : page.observations,
          cursor: page.next_cursor,
        }));
      } catch (caught) {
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
    [client, applied, onAuthError],
  );

  useEffect(() => {
    void fetchPage(null);
  }, [fetchPage, refreshToken]);

  useEffect(() => () => inFlight.current?.abort(), []);

  function apply(event: FormEvent) {
    event.preventDefault();
    const labels = labelsInput.split(",").map((l) => l.trim().toLowerCase()).filter(Boolean).slice(0, 10);
    setApplied({ labels, text: textInput.trim().slice(0, 100), order });
  }

  function clear() {
    setLabelsInput("");
    setTextInput("");
    setOrder("desc");
    setApplied({ labels: [], text: "", order: "desc" });
  }

  const filtered = applied.labels.length > 0 || applied.text !== "";
  const rows = state ? groupTimelineRows(state.items) : [];

  return (
    <section className="card" aria-labelledby="timeline-title" aria-busy={loading}>
      <div className="card-head">
        <h2 id="timeline-title">Evidence timeline</h2>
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
              <option value="desc">Newest</option>
              <option value="asc">Oldest</option>
            </select>
            <button type="submit" disabled={loading}>Search</button>
            <button type="button" className="ghost" onClick={clear} disabled={loading || (!filtered && order === "desc")}>
              Clear
            </button>
          </form>
          {error && <p role="alert" className="error">Could not load ({error.replaceAll("_", " ")}).</p>}
          {state && state.items.length === 0 && (
            <p className="empty">{filtered ? "No matches." : "Nothing recorded yet."}</p>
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
                return (
                  <li key={row.key} className={row.observations.length > 1 ? "row grouped" : "row"} title={detector}>
                    <time dateTime={first.captured_at}>
                      {shortTime(first.captured_at)}
                      {row.observations.length > 1 && <> – {shortTime(last.captured_at)}</>}
                    </time>
                    <span className="row-main">{rowTitle(row)}</span>
                    {enhancementTag(first) && (
                      <span className="enhance-tag" title="Brightness/contrast or sharpness was adjusted on the copy used for OCR and object detection. The original frame is unchanged.">{enhancementTag(first)}</span>
                    )}
                    {s.text.length > 0 && (
                      <span className="row-text">
                        {s.text.map((t, i) => (
                          <q key={i} dir="auto" className="ocr-snippet">{t}</q>
                        ))}
                      </span>
                    )}
                    {s.notes.map((n) => (
                      <span key={n.text} className={n.tone === "error" ? "note note-error" : "note"}>{n.text}</span>
                    ))}
                    {s.quality && <span className="note">Quality: {s.quality}</span>}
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
