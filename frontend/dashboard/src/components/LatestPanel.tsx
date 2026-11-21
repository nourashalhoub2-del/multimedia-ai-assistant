import type { Observation } from "../api/client";
import { shortTime, summarizeObservation } from "../panels/dashboardView";

/** Small auto-updating summary of the newest observation (objects + text read). */
export function LatestPanel({ observation }: { observation: Observation | null }) {
  const s = observation ? summarizeObservation(observation) : null;
  return (
    <aside className="card latest" aria-labelledby="latest-title">
      <div className="card-head">
        <h2 id="latest-title">Latest</h2>
        {observation && (
          <time className="count" dateTime={observation.captured_at}>{shortTime(observation.captured_at)}</time>
        )}
      </div>
      {!observation || !s ? (
        <p className="empty">Nothing yet.</p>
      ) : (
        <dl className="latest-list">
          <dt>Objects</dt>
          <dd>
            {observation.detections.length ? (
              <span className="chips">
                {s.objects.split(", ").map((label) => (
                  <span key={label} className="chip chip-accent">{label}</span>
                ))}
              </span>
            ) : (
              <span className="note">{s.objects}</span>
            )}
          </dd>
          <dt>Text read</dt>
          <dd>
            {s.text.length ? (
              s.text.map((t, i) => (
                <q key={i} dir="auto" className="ocr-snippet">{t}</q>
              ))
            ) : (
              <span className="note">—</span>
            )}
          </dd>
          {s.notes.map((n) => (
            <dd key={n.text} className={n.tone === "error" ? "note note-error" : "note"}>{n.text}</dd>
          ))}
          {s.quality && <dd className="note">Quality: {s.quality}</dd>}
        </dl>
      )}
    </aside>
  );
}
