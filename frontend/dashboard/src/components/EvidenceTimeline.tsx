import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, type ApiErrorKind, type Observation, type ViewerClient } from "../api/client";

/**
 * Evidence timeline over GET /sessions/{id}/observations (full-session search).
 * Server-side filters (object labels, recognised text), newest/oldest order,
 * cursor paging and request cancellation. Shows only what the backend returned:
 * when a step did not run it says so instead of "nothing detected".
 */

const QUALITY_TEXT: Record<string, string> = {
  image_too_dark: "Image too dark",
  image_blurry: "Image blurry",
  image_overexposed: "Image too bright",
};

export function analysisStepText(run: Observation["detection"], kind: "Objects" | "Text"): string | null {
  if (!run) return null;
  if (run.status === "skipped") {
    return run.issue === "cadence_5s" && kind === "Text"
      ? "Text: skipped (read every 5 s)"
      : `${kind}: skipped`;
  }
  if (run.status === "unavailable") return `${kind}: not analysed (${run.provider} unavailable)`;
  if (run.status === "failed") return `${kind}: analysis failed${run.issue ? ` (${run.issue.replaceAll("_", " ")})` : ""}`;
  return null;
}

/** Short tag for an enhanced frame, e.g. "enhanced: clahe+gamma"; null when the original was analysed. */
export function enhancementTag(observation: Pick<Observation, "enhancement">): string | null {
  const value = observation.enhancement?.trim();
  return value ? `enhanced: ${value}` : null;
}

function countLabels(observation: Observation): string {
  const counts = new Map<string, number>();
  for (const d of observation.detections) counts.set(d.label, (counts.get(d.label) ?? 0) + 1);
  return [...counts.entries()].map(([label, n]) => (n > 1 ? `${label} × ${n}` : label)).join(", ");
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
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

  return (
    <section aria-labelledby="timeline-title" aria-busy={loading}>
      <h2 id="timeline-title">Evidence timeline</h2>
      {unsupported ? (
        <p className="empty">This backend does not provide observation search yet.</p>
      ) : (
        <>
          <form className="timeline-filters" onSubmit={apply}>
            <div>
              <label htmlFor="timeline-labels">Objects (comma-separated)</label>
              <input id="timeline-labels" value={labelsInput} onChange={(e) => setLabelsInput(e.target.value)}
                     placeholder="door, chair" autoComplete="off" maxLength={300} />
            </div>
            <div>
              <label htmlFor="timeline-text">Recognised text contains</label>
              <input id="timeline-text" value={textInput} onChange={(e) => setTextInput(e.target.value)}
                     placeholder="EXIT" autoComplete="off" maxLength={100} dir="auto" />
            </div>
            <div>
              <label htmlFor="timeline-order">Order</label>
              <select id="timeline-order" value={order} onChange={(e) => setOrder(e.target.value as "desc" | "asc")}>
                <option value="desc">Newest first</option>
                <option value="asc">Oldest first</option>
              </select>
            </div>
            <div className="actions">
              <button type="submit" disabled={loading}>Search</button>
              <button type="button" className="secondary" onClick={clear} disabled={loading || (!filtered && order === "desc")}>
                Clear
              </button>
            </div>
          </form>
          <p role="status" aria-live="polite" className="muted">
            {loading ? "Loading observations…" : state ? `${state.items.length} observation${state.items.length === 1 ? "" : "s"} shown${filtered ? " (filtered)" : ""}.` : ""}
          </p>
          {error && <p role="alert" className="error">Observations could not be loaded ({error.replaceAll("_", " ")}).</p>}
          {state && state.items.length === 0 && (
            <p className="empty">{filtered ? "No observations match these filters." : "No observations have been recorded for this session."}</p>
          )}
          {state && state.items.length > 0 && (
            <ol className="evidence-list timeline">
              {state.items.map((o) => {
                const notes = [analysisStepText(o.detection, "Objects"), analysisStepText(o.ocr, "Text")].filter(Boolean);
                return (
                  <li key={o.observation_id}>
                    <time dateTime={o.captured_at}>{formatTime(o.captured_at)}</time>
                    <p>
                      <strong>Objects ({o.detections.length}):</strong>{" "}
                      {o.detections.length ? countLabels(o) : o.detection?.status === "ok" ? "none detected" : "not analysed"}
                    </p>
                    <p>
                      <strong>Text:</strong>{" "}
                      {o.ocr_lines.length ? (
                        o.ocr_lines.map((line, i) => (
                          <span key={i} dir="auto" lang={line.language ?? undefined} className="ocr-snippet">
                            “{line.text}”
                          </span>
                        ))
                      ) : o.ocr?.status === "ok" ? "none read" : "not analysed"}
                    </p>
                    {notes.map((n) => <p key={n} className="muted">{n}</p>)}
                    {enhancementTag(o) && (
                      <p><span className="enhance-tag" title="Brightness/contrast or sharpness was adjusted on the copy used for OCR and object detection. The original frame is unchanged.">{enhancementTag(o)}</span></p>
                    )}
                    {o.quality_issues.length > 0 && (
                      <p className="quality-warning">
                        Quality: {o.quality_issues.map((q) => QUALITY_TEXT[q] ?? q.replaceAll("_", " ")).join(", ")}
                      </p>
                    )}
                    {o.detection?.model_version && (
                      <p className="hint">Detector: {o.detection.provider} {o.detection.model_version}</p>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
          {state?.cursor && (
            <button type="button" className="secondary" onClick={() => void fetchPage(state.cursor)} disabled={loading}>
              {loading ? "Loading…" : "Load more observations"}
            </button>
          )}
        </>
      )}
    </section>
  );
}
