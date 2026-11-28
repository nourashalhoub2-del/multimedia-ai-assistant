"""Temporary, opt-in development tracing. Never log pixels, OCR, tokens or vectors."""
import hashlib
import json
import os

from app.services.questions.diagnostics import _salt, diagnostic_logger, trace


def enabled():
    return (os.environ.get("VIEWSENSE_HISTORY_TRACE") == "1"
            and os.environ.get("APP_ENV") in ("development", "test"))


def emit(stage, *, session_id=None, **values):
    if not enabled():
        return
    try:
        request = trace.get() or {}
        event = {"stage": stage, "request_id": request.get("request_id"),
                 "session_ref": request.get("session_ref") or (
                     hashlib.sha256(_salt + str(session_id).encode()).hexdigest()[:16]
                     if session_id is not None else None), **values}
        diagnostic_logger.info("history_trace %s", json.dumps(event, default=str, sort_keys=True))
    except Exception:  # Diagnostics must never affect an answer.
        pass


def frames(stage, evidence, **values):
    if not enabled():
        return
    items = []
    for f in evidence:
        p = getattr(f, "provenance", None)
        items.append({"frame_id": str(f.frame_id), "captured_at": f.captured_at,
            "detections": [{"label": d.label, "confidence": d.confidence} for d in f.detections],
            "quality": list(p.quality_issues) if p else getattr(f, "quality_issues", []),
            "detection_status": p.detection.status if p else getattr(f, "detection_status", None),
            "detection_provider": p.detection.provider if p else None,
            "detection_model": p.detection.model_version if p else None,
            "pipeline": p.pipeline_version if p else None,
            "provenance_present": p is not None if hasattr(f, "provenance") else None,
            "embedding_available": bool(f.clip_embedding) if hasattr(f, "clip_embedding") else None})
    emit(stage, frames=items, **values)


def postgres_query(memory, session_id, query, now, after, rows, page):
    """Compare SQL predicates with raw same-session rows, without returning them to Q&A."""
    if not enabled():
        return
    try:
        cutoff = memory._cutoff(now)
        # Read only and bounded. Expired content is not copied into diagnostics.
        with memory._db.transaction():
            raw = memory._db.execute("""
                SELECT o.observation_id, o.captured_at, o.purge_after, o.recorded_at,
                  (%s::text[] IS NULL OR EXISTS (SELECT 1 FROM observation_detections d
                    WHERE d.session_id=o.session_id AND d.observation_id=o.observation_id
                      AND d.label=ANY(%s::text[]))),
                  (%s::text IS NULL OR EXISTS (SELECT 1 FROM observation_ocr_lines t
                    WHERE t.session_id=o.session_id AND t.observation_id=o.observation_id
                      AND t.line_text ILIKE %s ESCAPE '\\')),
                  CASE WHEN o.purge_after > %s AND o.captured_at > %s THEN
                    jsonb_build_object('quality', o.evidence_json#>'{provenance,quality_issues}',
                      'quality_score', o.evidence_json->'quality_score',
                      'detection_status', o.detection_status, 'pipeline', o.pipeline_version,
                      'detection_provider', o.evidence_json#>'{provenance,detection,provider}',
                      'detection_model', o.evidence_json#>'{provenance,detection,model_version}',
                      'json_detections', o.evidence_json->'detections',
                      'embedding_available', o.clip_embedding IS NOT NULL,
                      'sql_detections', (SELECT jsonb_agg(jsonb_build_object(
                        'label', d.label, 'confidence', d.confidence, 'provider', d.provider))
                        FROM observation_detections d WHERE d.session_id=o.session_id
                          AND d.observation_id=o.observation_id)) END
                FROM visual_observations o WHERE o.session_id=%s
                ORDER BY o.captured_at DESC, o.observation_id DESC LIMIT 100
                """, (list(query.labels) or None, list(query.labels) or None,
                      query.text, _text_pattern(query.text), now, cutoff, session_id))
        selected = {str(f.frame_id) for f in page}
        sql_ids = {str(r[0]) for r in rows}
        page_ids = {str(r[0]) for r in rows[:query.limit]}
        details = []
        for fid, captured, expiry, recorded, label_match, text_match, metadata in raw:
            reasons = []
            if expiry <= now:
                reasons.append("expired_purge_after")
            if captured <= cutoff:
                reasons.append("expired_profile_cutoff")
            if query.since is not None and captured < query.since:
                reasons.append("before_query_since")
            if query.until is not None and captured >= query.until:
                reasons.append("at_or_after_query_until")
            if not label_match:
                reasons.append("sql_label_not_matched")
            if not text_match:
                reasons.append("sql_text_not_matched")
            key = (captured, fid)
            if (query.order == "desc" and key >= after) or (query.order == "asc" and key <= after):
                reasons.append("cursor_boundary")
            if not reasons and str(fid) not in sql_ids:
                reasons.append("sql_limit_or_concurrent_change")
            elif not reasons and str(fid) not in selected:
                reasons.append("page_limit" if str(fid) not in page_ids else "rebuild_identity_mismatch")
            details.append({"frame_id": fid, "captured_at": captured, "recorded_at": recorded,
                "purge_after": expiry, "age_seconds": (now-captured).total_seconds(),
                "rejections": reasons, "returned": str(fid) in selected, "metadata": metadata})
        emit("postgres_query", session_id=session_id, now=now, profile_cutoff=cutoff,
             labels=list(query.labels), since=query.since, until=query.until, limit=query.limit,
             order=query.order, raw_scan_limit=100, raw_scan_may_be_truncated=len(raw) == 100,
             candidates=details, sql_ids=[str(r[0]) for r in rows],
             rebuilt_ids=[str(f.frame_id) for f in page])
        frames("postgres_rebuilt", page, session_id=session_id)
    except Exception as exc:
        emit("postgres_trace_error", session_id=session_id, error_type=type(exc).__name__)


def _text_pattern(text):
    if not text:
        return None
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
