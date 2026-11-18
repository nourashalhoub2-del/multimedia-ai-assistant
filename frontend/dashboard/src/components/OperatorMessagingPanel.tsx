import { useState, type FormEvent } from "react";
import type { LiveStreamPhase } from "./LiveStreamPanel";
import { OPERATOR_MESSAGE_PLACEHOLDER } from "./operatorMessaging";

export interface OperatorMessagingPanelProps {
  sessionId: string;
  streamPhase: LiveStreamPhase | "disabled";
  /** When false, operator LiveKit grants are not available on this deployment. */
  operatorGrantsAvailable: boolean;
  onSend?: (text: string) => Promise<{ ok: boolean; error?: string }>;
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
    try {
      const result = await onSend!(draft);
      if (result.ok) {
        setStatus("Message sent via LiveKit data channel (if the room is connected).");
        setDraft("");
      } else {
        setStatus(result.error ?? "Could not send operator message.");
      }
    } finally {
      setBusy(false);
    }
  }

  const helper =
    streamPhase === "disabled"
      ? "Live stream is disabled or consent is off."
      : !operatorGrantsAvailable
        ? "Operator messaging requires LiveKit operator grants on the backend (Task 28)."
        : streamPhase !== "connected"
          ? "Connect to the LiveKit room before sending operator messages (Task 14)."
          : "Send a short text hint to the mobile client. The dashboard never publishes camera or microphone.";

  return (
    <section className="operator-panel" aria-labelledby="operator-messaging-title">
      <h2 id="operator-messaging-title">Operator messaging</h2>
      <p className="muted" role="status">
        {helper}
      </p>
      <form onSubmit={(e) => void submit(e)}>
        <label htmlFor="operator-message-input" className="filter-label">
          Message to mobile (max 500 characters)
        </label>
        <textarea
          id="operator-message-input"
          className="filter-input"
          rows={3}
          maxLength={500}
          value={draft}
          disabled={!canSend || busy}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={OPERATOR_MESSAGE_PLACEHOLDER}
        />
        <button type="submit" className="secondary" disabled={!canSend || busy || !draft.trim()}>
          {busy ? "Sending…" : "Send via data channel"}
        </button>
      </form>
      {status && (
        <p role="status" className="muted">
          {status}
        </p>
      )}
      <p className="hint">Session {sessionId}. Delivery is not confirmed until the mobile client reports the event (Task 52).</p>
    </section>
  );
}
