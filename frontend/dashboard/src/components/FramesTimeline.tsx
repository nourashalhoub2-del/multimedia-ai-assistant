import type { FramePreview } from "../api/client";
import {
  formatDetectionPreview,
  formatOcrPreview,
  formatQualityPercent,
  formatTimestamp,
} from "../panels/sessionData";

export interface FramesTimelineProps {
  frames: FramePreview[];
  filtered: FramePreview[];
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
}

export function FramesTimeline({ frames, filtered, hasMore, loadingMore, onLoadMore }: FramesTimelineProps) {
  return (
    <section className="frames-timeline" aria-labelledby="frames-timeline-title">
      <h2 id="frames-timeline-title">Evidence frames</h2>
      <p className="muted">Newest loaded frames with OCR and object-detection previews from the backend.</p>
      {frames.length === 0 ? (
        <p className="empty">No evidence has been recorded for this session.</p>
      ) : filtered.length === 0 ? (
        <p className="empty">No loaded evidence matches the filter.</p>
      ) : (
        <ol className="evidence-list timeline-ol">
          {filtered.map((frame) => (
            <li key={frame.frame_id}>
              <time dateTime={frame.captured_at}>{formatTimestamp(frame.captured_at)}</time>
              <p>
                <strong>Objects:</strong> {formatDetectionPreview(frame.detection_preview)}
              </p>
              <p dir="auto">
                <strong>Text:</strong> {formatOcrPreview(frame.ocr_preview)}
              </p>
              {formatQualityPercent(frame.quality_score) && (
                <p className="muted">Image quality estimate: {formatQualityPercent(frame.quality_score)}</p>
              )}
            </li>
          ))}
        </ol>
      )}
      {hasMore && (
        <button type="button" className="secondary" onClick={onLoadMore} disabled={loadingMore}>
          {loadingMore ? "Loading…" : "Load older evidence"}
        </button>
      )}
    </section>
  );
}
