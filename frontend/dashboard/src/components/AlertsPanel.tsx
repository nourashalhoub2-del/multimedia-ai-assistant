import type { ProactiveAlert } from "../api/client";
import { shortTime } from "../panels/dashboardView";
import { alertTone } from "../panels/consoleView";
import { AlertIcon } from "./console/AlertIcon";

export function alertDisplayGroups(alerts: ProactiveAlert[]): {
  latest: ProactiveAlert | null;
  timeline: ProactiveAlert[];
} {
  const timeline = [...alerts].sort((a, b) => b.seq - a.seq);
  return { latest: timeline.find((alert) => alert.announce) ?? null, timeline };
}

/** Warnings tab: newest first; red only for real warnings, information muted. */
export function AlertsPanel({ alerts }: { alerts: ProactiveAlert[] }) {
  const { timeline } = alertDisplayGroups(alerts);
  if (timeline.length === 0) {
    return <p className="empty">No warnings received in this session.</p>;
  }
  return (
    <ol className="alert-list" aria-label="Automatic warnings, newest first">
      {timeline.map((alert) => {
        const tone = alertTone(alert);
        return (
          <li key={alert.event_id} className={`alert-card ${tone === "warning" ? "alert-warning" : "alert-info"}`}>
            <span className="alert-icon"><AlertIcon type={alert.alert_type} /></span>
            <strong>
              <span className="visually-hidden">{tone === "warning" ? "Warning: " : "Information: "}</span>
              {alert.message}
            </strong>
            <span>
              <time dateTime={alert.timestamp}>{shortTime(alert.timestamp)}</time>
              {!alert.announce && <small> · Information only — not announced</small>}
              {alert.announce && tone === "info" && <small> · Spoken information</small>}
              {tone === "warning" && <small> · Sound and vibration on the phone</small>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
