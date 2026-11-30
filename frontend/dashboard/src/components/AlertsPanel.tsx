import type { ProactiveAlert } from "../api/client";

export function alertDisplayGroups(alerts: ProactiveAlert[]): {
  latest: ProactiveAlert | null;
  timeline: ProactiveAlert[];
} {
  const timeline = [...alerts].sort((a, b) => b.seq - a.seq);
  return { latest: timeline.find((alert) => alert.announce) ?? null, timeline };
}

function formatTime(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

export function AlertsPanel({ alerts }: { alerts: ProactiveAlert[] }) {
  const { latest, timeline } = alertDisplayGroups(alerts);
  return (
    <section aria-labelledby="warnings-title">
      <h2 id="warnings-title">Automatic warnings</h2>
      <div className="warning-latest" aria-live="polite">
        <h3>Latest</h3>
        {latest ? (
          <p><strong>{latest.message}</strong> <time dateTime={latest.timestamp}>{formatTime(latest.timestamp)}</time></p>
        ) : (
          <p className="empty">No warnings received.</p>
        )}
      </div>
      {timeline.length > 0 && (
        <div className="warning-timeline">
          <h3>Timeline</h3>
          <ol className="evidence-list timeline-ol">
            {timeline.map((alert) => (
              <li key={alert.event_id}>
                <time dateTime={alert.timestamp}>{formatTime(alert.timestamp)}</time>
                <p>{alert.message}</p>
                {!alert.announce && <small>Information only — not announced</small>}
                {alert.announce && alert.severity === "information" && <small>Spoken information</small>}
              </li>
            ))}
          </ol>
        </div>
      )}
    </section>
  );
}
