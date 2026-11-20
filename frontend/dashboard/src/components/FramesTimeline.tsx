import type { FramePreview } from "../api/client";
import {
  formatDetectionPreview,
  formatOcrPreview,
  formatQualityPercent,
} from "../panels/sessionData";
import { shortTime } from "../panels/dashboardView";

export interface FramesTimelineProps {
  frames: FramePreview[];
  filtered: FramePreview[];
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
}

export function FramesTimeline({ frames, filtered, hasMore, loadingMore, onLoadMore }: FramesTimelineProps) {
  return (
    <section aria-labelledby="frames-timeline-title">
      <h3 id="frames-timeline-title">Evidence frames</h3>
      {frames.length === 0 ? (
        <p className="empty">None recorded.</p>
      ) : filtered.length === 0 ? (
        <p className="empty">No matches for the Q&amp;A search.</p>
      ) : (
        <ol className="rows">
          {filtered.map((frame) => (
            <li key={frame.frame_id} className="row">
              <time dateTime={frame.captured_at}>{shortTime(frame.captured_at)}</time>
              <span className="row-main">{formatDetectionPreview(frame.detection_preview)}</span>
              <span className="row-text" dir="auto">{formatOcrPreview(frame.ocr_preview)}</span>
              {formatQualityPercent(frame.quality_score) && (
                <span className="note">Quality {formatQualityPercent(frame.quality_score)}</span>
              )}
            </li>
          ))}
        </ol>
      )}
      {hasMore && (
        <button type="button" className="ghost" onClick={onLoadMore} disabled={loadingMore}>
          {loadingMore ? "Loading…" : "Older frames"}
        </button>
      )}
    </section>
  );
}
