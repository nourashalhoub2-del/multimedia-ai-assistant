import type { ReactNode } from "react";
import type { HistoryItem } from "../api/client";
import { formatEvidenceRefSummary } from "../panels/sessionData";
import { shortTime } from "../panels/dashboardView";

export interface QaHistoryPanelProps {
  items: HistoryItem[];
  filtered: HistoryItem[];
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
  /** Search box rendered in the card header. */
  search?: ReactNode;
}

export function QaHistoryPanel({ items, filtered, hasMore, loadingMore, onLoadMore, search }: QaHistoryPanelProps) {
  return (
    <section className="card" aria-labelledby="qa-history-title">
      <div className="card-head">
        <h2 id="qa-history-title">Questions &amp; answers</h2>
        {search}
      </div>
      {items.length === 0 ? (
        <p className="empty">No questions yet.</p>
      ) : filtered.length === 0 ? (
        <p className="empty">No matches.</p>
      ) : (
        <ul className="qa-list">
          {filtered.map((item) => {
            const why = [
              item.uncertainty.reason_code?.replaceAll("_", " "),
              item.uncertainty.message,
            ].filter(Boolean).join(" — ");
            return (
              <li key={item.answer_id} lang={item.language} dir={item.language === "ar" ? "rtl" : "ltr"}>
                <p className="qa-q">
                  <time dateTime={item.created_at}>{shortTime(item.created_at)}</time>
                  {item.question_text}
                </p>
                <p className="qa-a">{item.answer_text}</p>
                <p className="qa-meta">
                  <span className="chip">Source: {item.answer_source?.replaceAll("_", " ") ?? "unrecorded"}</span>
                  <span className="chip">Generation: {item.generation_status?.replaceAll("_", " ") ?? "unrecorded"}</span>
                  {item.fallback_reason && <span className="chip">Fallback: {item.fallback_reason}</span>}
                  {item.generation_eligibility_reason && <span className="chip">Generation route: {item.generation_eligibility_reason.replaceAll("_", " ")}</span>}
                  <span className="chip" title={why || undefined}>Uncertainty: {item.uncertainty.level}</span>
                  <span className="chip" title={formatEvidenceRefSummary(item.evidence_refs)}>
                    Evidence: {item.evidence_refs.length}
                  </span>
                </p>
              </li>
            );
          })}
        </ul>
      )}
      {hasMore && (
        <button type="button" className="ghost" onClick={onLoadMore} disabled={loadingMore}>
          {loadingMore ? "Loading…" : "Older answers"}
        </button>
      )}
    </section>
  );
}
