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
        setStatus("Sent (delivery not confirmed).");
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
      ? "Live stream off"
      : !operatorGrantsAvailable
        ? "Operator grants not enabled on backend"
        : streamPhase !== "connected"
          ? "Join the live stream first"
          : "Text only — the dashboard never publishes camera or microphone";

  return (
    <section aria-labelledby="operator-messaging-title">
      <h3 id="operator-messaging-title">Operator message</h3>
      <p className="note" role="status" title={`Session ${sessionId}`}>
        {helper}
      </p>
      <form className="operator-form" onSubmit={(e) => void submit(e)}>
        <label htmlFor="operator-message-input" className="visually-hidden">
          Message to phone (max 500 characters)
        </label>
        <textarea
          id="operator-message-input"
          rows={2}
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
