import type { ReactNode } from "react";
import type { Capabilities, Health } from "../../api/client";
import { metricLines } from "../../panels/dashboardView";
import {
  componentStatus,
  languageCertification,
  languageNames,
  systemKpis,
} from "../../panels/consoleView";
import type { LiveStreamPhase } from "../LiveStreamPanel";

function Status({ component }: { component: Capabilities["ocr"] | null | undefined }) {
  const s = componentStatus(component);
  return <span className={`pill ${s.tone === "ok" ? "pill-ok" : s.tone === "error" ? "pill-error" : ""}`}>{s.label}</span>;
}

/** System tab: a few readable KPIs, plain capability states, raw counters collapsed. */
export function SystemTab({ caps, health, streamPhase, children }: {
  caps: Capabilities | null;
  health: Health | null;
  streamPhase: LiveStreamPhase | "disabled";
  /** Extra sections (e.g. recent frame summaries). */
  children?: ReactNode;
}) {
  const kpis = systemKpis(caps, streamPhase);
  const raw = [
    ...metricLines(caps?.vision_metrics ?? null),
    ...metricLines(caps?.livekit ?? null, "livekit › "),
  ];
  return (
    <div className="system-tab" style={{ display: "grid", gap: "1rem" }}>
      <ul className="kpi-grid" aria-label="Key figures" style={{ listStyle: "none", margin: 0, padding: 0 }}>
        {kpis.map((k) => (
          <li key={k.label} className="kpi">
            <span className="kpi-value">{k.value}</span>
            <span className="kpi-label">{k.label}</span>
          </li>
        ))}
      </ul>

      <div className="system-grid">
        <section aria-labelledby="caps-title">
          <h3 id="caps-title" className="section-label">What the backend can do</h3>
          {caps ? (
            <dl className="facts">
              <dt>Object recognition</dt><dd><Status component={caps.object_detection} /></dd>
              <dt>Text reading</dt><dd><Status component={caps.ocr} /></dd>
              <dt>Speech to text</dt><dd><Status component={caps.speech_to_text} /></dd>
              <dt>Spoken answers</dt><dd><Status component={caps.text_to_speech} /></dd>
              {caps.vision_language_model && (
                <><dt>Scene descriptions</dt><dd><Status component={caps.vision_language_model} />
                  {caps.generation_worker_busy ? <span className="note"> working…</span> : null}</dd></>
              )}
              <dt>Frame analysis</dt><dd>{caps.frame_ingestion_enabled ? "On" : "Off"}</dd>
              <dt>Live video</dt><dd>{caps.media_streaming_enabled ? "On" : "Off"}</dd>
              <dt>Automatic warnings</dt><dd>{caps.proactive_alerts_enabled ? "On" : "Off"}</dd>
              <dt>Answer languages</dt><dd>{languageNames(caps.answer_languages)}</dd>
              {caps.answer_language_certification && (
                <><dt>Language quality</dt><dd>{languageCertification(caps.answer_language_certification)}</dd></>
              )}
            </dl>
          ) : (
            <p className="empty">The backend did not report its capabilities.</p>
          )}
        </section>
        <section aria-labelledby="backend-title">
          <h3 id="backend-title" className="section-label">Backend</h3>
          <dl className="facts">
            <dt>Status</dt>
            <dd>{health ? <span className="pill pill-ok">Reachable</span> : <span className="pill pill-error">Health check failed</span>}</dd>
            {health && <><dt>Version</dt><dd>{health.version}</dd><dt>Environment</dt><dd>{health.environment}</dd></>}
          </dl>
        </section>
      </div>

      {children}

      <details className="raw-metrics">
        <summary>Raw metrics ({raw.length})</summary>
        {raw.length ? (
          <ul className="metric-list">{raw.map((line) => <li key={line}>{line}</li>)}</ul>
        ) : (
          <p className="empty">None reported.</p>
        )}
      </details>
    </div>
  );
}
