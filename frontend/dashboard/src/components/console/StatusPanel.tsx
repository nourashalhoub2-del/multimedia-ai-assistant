import type { Observation, ProactiveAlert } from "../../api/client";
import { countLabels, shortTime } from "../../panels/dashboardView";
import { alertTone, qualityChips, readableLines } from "../../panels/consoleView";
import { AlertIcon } from "./AlertIcon";
import { alertDisplayGroups } from "../AlertsPanel";

/** Right-hand "now" panel: objects, readable text, latest warning and image quality. */
export function StatusPanel({ observation, alerts, alertsEnabled }: {
  observation: Observation | null;
  alerts: ProactiveAlert[];
  alertsEnabled: boolean;
}) {
  const objects = observation?.detections.length ? countLabels(observation).split(", ") : [];
  const text = observation ? readableLines(observation.ocr_lines) : [];
  const quality = observation ? qualityChips(observation.quality_issues) : [];
  const latest = alertDisplayGroups(alerts).latest;
  const tone = latest ? alertTone(latest) : "info";

  return (
    <section className="card" aria-labelledby="now-title">
      <div className="card-head">
        <h2 id="now-title">Now</h2>
        {observation && (
          <time className="count" dateTime={observation.captured_at}>Seen {shortTime(observation.captured_at)}</time>
        )}
      </div>

      <h3 className="section-label">Objects</h3>
      {!observation ? (
        <p className="empty">Waiting for the first analysed frame…</p>
      ) : objects.length ? (
        <ul className="chips" aria-label="Objects seen now" style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {objects.map((label) => <li key={label} className="chip chip-object">{label}</li>)}
        </ul>
      ) : (
        <p className="empty">{observation.detection?.status === "ok" ? "No objects recognised" : "Objects not analysed"}</p>
      )}

      <h3 className="section-label">Text read</h3>
      {text.length ? (
        <div className="status-text">
          {text.map((line) => <p key={line} className="text-line" dir="auto">{line}</p>)}
        </div>
      ) : (
        <p className="empty">No readable text</p>
      )}

      {alertsEnabled && (
        <>
          <h3 className="section-label">Latest warning</h3>
          <div aria-live="polite">
            {latest ? (
              <div className={`alert-card ${tone === "warning" ? "alert-warning" : "alert-info"}`}>
                <span className="alert-icon"><AlertIcon type={latest.alert_type} /></span>
                <strong>{tone === "warning" ? "Warning: " : "Information: "}{latest.message}</strong>
                <time dateTime={latest.timestamp}>{shortTime(latest.timestamp)}</time>
              </div>
            ) : (
              <p className="empty">No warnings received</p>
            )}
          </div>
        </>
      )}

      {quality.length > 0 && (
        <>
          <h3 className="section-label">Image quality</h3>
          <div className="chips">
            {quality.map((q) => <span key={q} className="chip chip-quality">{q}</span>)}
          </div>
        </>
      )}
    </section>
  );
}
