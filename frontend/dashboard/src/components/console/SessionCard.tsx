import { useState } from "react";
import type { Session } from "../../api/client";
import { shortTime } from "../../panels/dashboardView";
import { consentLabel, shortSessionId } from "../../panels/consoleView";

const STATUS_TEXT: Record<Session["status"], string> = {
  active: "Active",
  ended: "Ended",
  expired: "Expired",
};

/** Session facts in plain words. Never shows a credential. */
export function SessionCard({ session }: { session: Session }) {
  const [copied, setCopied] = useState<"ok" | "failed" | null>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(session.session_id);
      setCopied("ok");
    } catch {
      setCopied("failed");
    }
  }

  const consent = session.consent;
  return (
    <section className="card" aria-labelledby="session-title">
      <div className="card-head">
        <h2 id="session-title">Session</h2>
        <span className={session.status === "active" ? "pill pill-ok" : "pill"}>{STATUS_TEXT[session.status]}</span>
      </div>
      <dl className="facts">
        <dt>Session</dt>
        <dd>
          <span className="id-row">
            <span className="mono" title={session.session_id}>{shortSessionId(session.session_id)}</span>
            <button type="button" className="ghost icon" onClick={() => void copy()}
              aria-label="Copy full session ID">⧉</button>
            <span role="status" className="note">{copied === "ok" ? "Copied" : copied === "failed" ? "Copy not allowed" : ""}</span>
          </span>
        </dd>
        <dt>Ends at</dt>
        <dd>{shortTime(session.expires_at)}</dd>
        <dt>Camera</dt>
        <dd>{consentLabel(consent.camera)}</dd>
        <dt>Live video</dt>
        <dd>{consentLabel(consent.live_stream)}</dd>
        <dt>Microphone</dt>
        <dd>{consentLabel(consent.microphone)}</dd>
        <dt>Photos kept</dt>
        <dd>{consent.image_storage ? "Allowed (short-lived, private)" : "Not kept"}</dd>
      </dl>
    </section>
  );
}
