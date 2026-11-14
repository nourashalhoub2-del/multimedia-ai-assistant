import type { HistoryItem } from "../api/client";
import { formatEvidenceRefSummary, formatTimestamp } from "../panels/sessionData";

export interface QaHistoryPanelProps {
  items: HistoryItem[];
  filtered: HistoryItem[];
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
}

export function QaHistoryPanel({ items, filtered, hasMore, loadingMore, onLoadMore }: QaHistoryPanelProps) {
  return (
    <section className="qa-history" aria-labelledby="qa-history-title">
      <h2 id="qa-history-title">Questions and answers</h2>
      {items.length === 0 ? (
        <p className="empty">No questions have been asked in this session.</p>
      ) : filtered.length === 0 ? (
        <p className="empty">No loaded answers match the filter.</p>
      ) : (
        <ul className="history-list">
          {filtered.map((item) => (
            <li key={item.answer_id} lang={item.language} dir={item.language === "ar" ? "rtl" : "ltr"}>
              <time dateTime={item.created_at}>{formatTimestamp(item.created_at)}</time>
              <p>
                <strong>Q:</strong> {item.question_text}
              </p>
              <p>
                <strong>A:</strong> {item.answer_text}
              </p>
              <p className={`uncertainty uncertainty-${item.uncertainty.level}`}>
                Uncertainty: {item.uncertainty.level}
                {item.uncertainty.reason_code
                  ? ` — ${item.uncertainty.reason_code.replaceAll("_", " ")}`
                  : ""}
                {item.uncertainty.message ? ` — ${item.uncertainty.message}` : ""}
              </p>
              <p className="hint evidence-ref-line">
                Evidence ({item.evidence_refs.length}): {formatEvidenceRefSummary(item.evidence_refs)}
              </p>
            </li>
          ))}
        </ul>
      )}
      {hasMore && (
        <button type="button" className="secondary" onClick={onLoadMore} disabled={loadingMore}>
          {loadingMore ? "Loading…" : "Load older answers"}
        </button>
      )}
    </section>
  );
}
