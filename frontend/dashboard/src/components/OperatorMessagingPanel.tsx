import { useState, type FormEvent } from "react";
import type { LiveStreamPhase, OperatorSendResult } from "./LiveStreamPanel";
import { OPERATOR_MESSAGE_PLACEHOLDER } from "./operatorMessaging";

export interface OperatorMessagingPanelProps {
  sessionId: string;
  streamPhase: LiveStreamPhase | "disabled";
  /** When false, operator LiveKit grants are not available on this deployment. */
  operatorGrantsAvailable: boolean;
  onSend?: (text: string) => Promise<OperatorSendResult>;
}

export function OperatorMessagingPanel({
  sessionId,
  streamPhase,
  operatorGrantsAvailable,
  onSend,
}: OperatorMessagingPanelProps) {
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const canSend =
    operatorGrantsAvailable && streamPhase === "connected" && typeof onSend === "function";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!canSend || !draft.trim()) return;
    setBusy(true);
    setStatus(null);
    setStatus("Sending…");
    try {
      const result = await onSend!(draft);
      if (result.ok) {
        setStatus(result.delivered ? "Delivered to the phone." : "Sent — the phone has not confirmed it yet.");
        setDraft("");
      } else {
        setStatus(result.error ?? "Could not send.");
      }
    } finally {
      setBusy(false);
    }
  }

  const helper =
    streamPhase === "disabled"
      ? "Live video is off, so messages cannot be sent."
      : !operatorGrantsAvailable
        ? "Messaging is not enabled on the backend."
        : streamPhase !== "connected"
          ? "Waiting for the live video to connect…"
          : "Type a short message for the phone user.";

  return (
    <section className="card" aria-labelledby="operator-messaging-title">
      <div className="card-head">
        <h2 id="operator-messaging-title">Message the user</h2>
        <span className={canSend ? "pill pill-ok" : "pill"}>{canSend ? "Ready" : "Not available"}</span>
      </div>
      <p className="note" role="status" title={`Session ${sessionId}`}>
        {helper}
      </p>
      <p className="note">Text only: your message is shown on the phone. The dashboard never publishes camera or microphone.</p>
      <form className="operator-form" onSubmit={(e) => void submit(e)}>
        <label htmlFor="operator-message-input" className="visually-hidden">
          Message to the user (max 500 characters)
        </label>
        <textarea
          id="operator-message-input"
          rows={3}
          maxLength={500}
          value={draft}
          disabled={!canSend || busy}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={OPERATOR_MESSAGE_PLACEHOLDER}
        />
        <button type="submit" disabled={!canSend || busy || !draft.trim()}>
          {busy ? "Sending…" : "Send"}
        </button>
      </form>
      {status && (
        <p role="status" className="note">
          {status}
        </p>
      )}
    </section>
  );
}
