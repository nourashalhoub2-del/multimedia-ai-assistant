import type { ReactNode } from "react";
import type { HistoryItem } from "../api/client";
import { formatEvidenceRefSummary } from "../panels/sessionData";
import { shortTime } from "../panels/dashboardView";
import { certaintyBadge } from "../panels/consoleView";

export interface QaHistoryPanelProps {
  items: HistoryItem[];
  filtered: HistoryItem[];
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
  /** Search box rendered above the conversation. */
  search?: ReactNode;
}

/** Chat-style list: question (right), answer (left), time and a certainty badge. */
export function QaHistoryPanel({ items, filtered, hasMore, loadingMore, onLoadMore, search }: QaHistoryPanelProps) {
  return (
    <div className="qa-panel" style={{ display: "grid", gap: "0.75rem" }}>
      {search && <div className="search-row">{search}</div>}
      {items.length === 0 ? (
        <p className="empty">No questions yet. Questions asked on the phone appear here.</p>
      ) : filtered.length === 0 ? (
        <p className="empty">No questions match your search.</p>
      ) : (
        <ul className="qa-list">
          {filtered.map((item) => {
            const badge = certaintyBadge(item.uncertainty.level);
            const why = [
              item.uncertainty.reason_code?.replaceAll("_", " "),
              item.uncertainty.message,
            ].filter(Boolean).join(" — ");
            return (
              <li key={item.answer_id} className="qa-item" lang={item.language} dir={item.language === "ar" ? "rtl" : "ltr"}>
                <p className="qa-q"><span className="visually-hidden">Question: </span>{item.question_text}</p>
                <p className="qa-a"><span className="visually-hidden">Answer: </span>{item.answer_text}</p>
                <p className="qa-meta" dir="ltr">
                  <time dateTime={item.created_at}>{shortTime(item.created_at)}</time>
                  <span className={`chip chip-${badge.tone}`} title={why || undefined}>{badge.label}</span>
                  <span className="chip" title={formatEvidenceRefSummary(item.evidence_refs)}>
                    Evidence: {item.evidence_refs.length}
                  </span>
                </p>
                <details className="qa-details" dir="ltr">
                  <summary>How this answer was made</summary>
                  <p className="qa-meta">
                    <span className="chip">Source: {item.answer_source?.replaceAll("_", " ") ?? "unrecorded"}</span>
                    <span className="chip">Generation: {item.generation_status?.replaceAll("_", " ") ?? "unrecorded"}</span>
                    {item.fallback_reason && <span className="chip">Fallback: {item.fallback_reason}</span>}
                    {item.generation_eligibility_reason && <span className="chip">Generation route: {item.generation_eligibility_reason.replaceAll("_", " ")}</span>}
                  </p>
                </details>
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
    </div>
  );
}
