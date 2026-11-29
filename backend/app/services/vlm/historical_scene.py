"""Bounded retained-candidate selection, one model call and snapshot revalidation."""
from __future__ import annotations

import io
import re
import time
from dataclasses import replace
from datetime import timedelta
from app.core.exceptions import UnauthorizedError, ForbiddenError

from app.schemas.evidence import EvidenceRef, Uncertainty
from app.schemas.vlm import EvidenceFrame, VlmAnswerDraft
from app.services.grounding.evidence import select_evidence
from app.services.grounding.intent import classify, classify_with_target, normalize_question, parse_time_window
from app.services.grounding.labels import find_requested_label
from app.services.inference_gate import InferenceBusy, heavy_inference
from app.services.questions.diagnostics import add_time, record
from app.services.vision.image_anonymizer import MAX_JPEG_BYTES
from app.services.vlm.smol_vlm_grounding import evidence_gate
from app.services.vlm.smol_vlm_runtime import SmolVlmCheckpointError, run_smol_vlm_inference, scoped_generation_threads
from app.services.vlm.contextual_grounding import build_visual_claims, verify_contextual_description, verified_enrichment

_DESCRIPTION = re.compile(r"\b(?:describe|description|scene|image|picture)\b|^what did you see (?:earlier|before|previously)[?.! ]*$")
_EXCLUDED = re.compile(r"\b(?:count|how many|number|room|text|read|word|sign|label|left|right|beside|near|behind|above|below|under|colour|color|safe|compare|first|oldest|at|ago)\b")


def is_historical_scene_question(question: str, language: str) -> bool:
    """Keep object/time facts, OCR, counting, Arabic and safety on existing routes."""
    q = normalize_question(question)
    return (language == "en" and classify(q) == "history" and bool(_DESCRIPTION.search(q))
            and not _EXCLUDED.search(q) and find_requested_label(q, ()) is None)


def is_current_scene_question(question: str, language: str) -> bool:
    q = normalize_question(question)
    # The shared intent classifier owns precedence: safety, OCR, room numbers,
    # counting, appearance, history and object confirmation remain deterministic.
    intent, _ = classify_with_target(q, ())
    return language == "en" and intent == "scene"


def _decode(jpeg):
    from PIL import Image
    if not 0 < len(jpeg) <= MAX_JPEG_BYTES:
        raise ValueError("invalid retained image size")
    with Image.open(io.BytesIO(jpeg)) as image:
        if image.format != "JPEG" or not (16 <= image.width <= 640 and 16 <= image.height <= 640):
            raise ValueError("invalid retained image format or dimensions")
        image = image.convert("RGB")
        image.thumbnail((512, 512))
        return image.tobytes(), image.width, image.height


def _snapshot_frame(snapshot):
    return EvidenceFrame.from_frame_evidence(snapshot.evidence)


def _same_frame(a, b):
    return a.model_dump(exclude={"relevance_score"}) == b.model_dump(exclude={"relevance_score"})


def _verify_description(answer, selection, policy, claims=None):
    return verify_contextual_description(answer, selection, policy, claims)


def generate_historical_scene(provider, context, *, images, authorize, memory):
    """Called only by the explicitly enabled authenticated question service.

    Use the provider's existing request slot, loader and shared inference gate.
    Authorization and the exact JPEG/evidence/consent snapshot are checked again
    after inference. No transaction or raw image survives this call.
    """
    record(answer_source="template", generation_outcome="not_requested")
    last_read_failed = False

    def unavailable_reason(frame=None):
        diagnose = getattr(images, "diagnose_unavailable", None)
        if not callable(diagnose):
            return "historical_image_unavailable"
        try:
            return diagnose(context.session_id,
                observation_id=frame.frame_id if frame else None,
                captured_at=frame.captured_at if frame else None,
                since=provider._clock()-min(parse_time_window(context.question_text)
                    or timedelta(seconds=180), timedelta(seconds=180)),
                until=provider._clock()-provider._policy.current_window)
        except Exception:
            return "historical_image_storage_error"

    def read_snapshot(frame):
        nonlocal last_read_failed
        last_read_failed = False
        try:
            return images.read_snapshot(context.session_id, frame.frame_id, frame.captured_at)
        except (UnauthorizedError, ForbiddenError):
            raise
        except Exception:
            last_read_failed = True
            record(historical_image_detail="storage_read_error")
            return None  # SQL/decoding availability failures are never generation.

    def choose_candidate(selection):
        reason, detail = unavailable_reason(), None
        for frame in selection.historical:
            if frame.frame_id not in context.retrieved_frame_ids:
                continue
            authorize(context.session_id)
            age = provider._clock()-frame.captured_at
            if not provider._policy.current_window < age < timedelta(seconds=180):
                reason, detail = "historical_image_expired", "outside_retained_window"
                continue
            snapshot = read_snapshot(frame)
            if snapshot is None:
                reason, detail = (("historical_image_storage_error", "storage_read_error")
                                  if last_read_failed else (unavailable_reason(frame), None))
                continue
            original = next(f for f in context.evidence_frames
                            if f.frame_id == frame.frame_id and f.captured_at == frame.captured_at)
            if snapshot.evidence.session_id != context.session_id or not _same_frame(_snapshot_frame(snapshot), original):
                reason, detail = "historical_image_unavailable", "evidence_snapshot_mismatch"
                continue
            if frame.quality_issues or frame.detection_status != "ok":
                reason = "historical_image_unsuitable"
                detail = "capture_quality" if frame.quality_issues else "detection_not_ok"
                continue
            reliable = frame.model_copy(update={
                "detections": [d for d in frame.detections if d.confidence >= provider.gate_policy.min_confidence],
                "ocr_lines": [l for l in frame.ocr_lines if frame.ocr_status == "ok"
                              and l.confidence >= provider.gate_policy.min_confidence]})
            single = replace(selection, intent="scene", current=[reliable], historical=[],
                             ocr_observed=frame.ocr_status == "ok", detection_observed=True)
            gate = evidence_gate(single, target=None, policy=provider.gate_policy)
            if gate:
                reason, detail = "historical_image_unsuitable", "insufficient_grounding:"+gate
                continue
            try:
                pixels = _decode(snapshot.jpeg)
            except (OSError, ValueError):
                reason, detail = "historical_image_decode_failed", "invalid_jpeg"
                continue
            record(historical_image_detail=None)
            return (frame, snapshot, reliable, single, pixels), None
        record(historical_image_detail=detail)
        return None, reason

    def fallback(reason, *, rejected=None):
        # Never cite a snapshot that expired or was deleted during model work.
        if authorize is not None:
            authorize(context.session_id)
        try:
            fresh = memory.fetch_observations(context.session_id,
                list(dict.fromkeys(f.frame_id for f in context.evidence_frames))) if memory else []
            fresh = [f for f in fresh if f.session_id == context.session_id
                     and timedelta(0) <= provider._clock()-f.captured_at < timedelta(seconds=180)]
        except Exception:
            fresh = []
        draft = provider._templates.generate_answer(context.model_copy(update={
            "evidence_frames": [EvidenceFrame.from_frame_evidence(f) for f in fresh]}))
        record(answer_source="template", smolvlm_status=reason,
               generation_outcome="rejected" if rejected else "fallback",
               generation_rejection=rejected, fallback_reason=reason)
        return draft.model_copy(update={"provider_name": provider.provider_name, "used_fallback": True,
            "uncertainty": draft.uncertainty.model_copy(update={"level": "high", "reason_code": reason})})

    if not is_historical_scene_question(context.question_text, context.language):
        return provider._templates.generate_answer(context)
    if images is None or authorize is None or memory is None:
        record(generation_eligibility_reason="historical_services_unavailable")
        return fallback("historical_image_unavailable")
    authorize(context.session_id)
    if not provider._request_slot.acquire(blocking=False):
        record(smolvlm_detail="request_in_flight")
        return fallback("inference_busy")
    provider._worker_busy = True
    try:
        selection = select_evidence(context.evidence_frames, intent="history", now=provider._clock(),
            policy=provider._policy, pinned=frozenset(context.retrieved_frame_ids),
            window=parse_time_window(context.question_text))
        try:
            candidate, reason = choose_candidate(selection)
            if candidate is None:
                return fallback(reason)
            frame, snapshot, reliable, single, (rgb, width, height) = candidate
            claims = build_visual_claims(reliable, rgb=rgb, width=width, height=height,
                                         min_confidence=provider.gate_policy.min_confidence)
            provider._ensure_runtime()
            # Loading may outlive retention or consent: check again before pixels
            # enter the model, and again after the shared gate's bounded wait.
            authorize(context.session_id)
            if read_snapshot(frame) != snapshot:
                return fallback("historical_image_invalidated")
            with heavy_inference("vlm", blocking=provider._gate_wait > 0, timeout_seconds=provider._gate_wait):
                authorize(context.session_id)
                if read_snapshot(frame) != snapshot:
                    return fallback("historical_image_invalidated")
                record(model_image_available=True, model_frame_id=str(frame.frame_id),
                       model_capture_at=frame.captured_at.isoformat(), generation_outcome="attempted")
                started = time.perf_counter()
                try:
                    with scoped_generation_threads(provider._four_thread_scope):
                        answer, level = run_smol_vlm_inference(provider._loaded,
                            rgb=rgb, width=width, height=height,
                            question="Describe this image briefly.",
                            ocr_snippets=[l.text for l in reliable.ocr_lines],
                            detection_labels=sorted({d.label for d in reliable.detections}),
                            visual_claims=claims.prompt_facts(),
                            max_new_tokens=min(provider._max_new_tokens, 32), language="en",
                            timeout_seconds=min(provider._timeout, 6.0))
                finally:
                    add_time("model_generation_ms", time.perf_counter()-started)
            rejected = _verify_description(answer.strip(), single, provider.gate_policy, claims)
            partial = None
            if level == "high":
                rejected = rejected or "model_uncertain"
            elif rejected:
                partial = verified_enrichment(answer.strip(), single, provider.gate_policy, claims)
        except InferenceBusy:
            record(smolvlm_detail="inference_gate_busy")
            return fallback("inference_busy")
        except TimeoutError:
            return fallback("inference_timeout")
        except MemoryError:
            return fallback("memory_pressure")
        except (OSError, ValueError, RuntimeError, SmolVlmCheckpointError) as exc:
            record(smolvlm_detail=getattr(exc, "detail", "historical_model_runtime_error"))
            return fallback("historical_generation_unavailable")
        # Authorization exceptions are deliberately not swallowed.
        authorize(context.session_id)
        valid = read_snapshot(frame) == snapshot
        if not valid:
            return fallback("historical_image_invalidated")
        if not provider._policy.current_window < provider._clock()-frame.captured_at < timedelta(seconds=180):
            return fallback("historical_image_expired")
        if rejected and partial is None:
            return fallback("historical_model_rejected:"+rejected, rejected=rejected)
        if partial:
            baseline = provider._templates.generate_answer(context.model_copy(update={
                "evidence_frames": [EvidenceFrame.from_frame_evidence(snapshot.evidence)]}))
            answer = baseline.answer_text + " " + partial
        record(generation_outcome="partial_verified" if partial else "accepted",
               answer_source="verified_enrichment" if partial else "generation", smolvlm_status="historical_success")
        if partial:
            record(generation_rejection=rejected)
        age = max(0, int((provider._clock()-frame.captured_at).total_seconds()))
        return VlmAnswerDraft(answer_text=f"Earlier image ({age} seconds ago): {answer.strip()}",
            language="en", uncertainty=Uncertainty(level="medium", reason_code="historical_verified_enrichment" if partial else "historical_model_answer",
                message="One retained anonymized image; recognition may be incomplete."),
            evidence_refs=[EvidenceRef(frame_id=frame.frame_id, captured_at=frame.captured_at,
                detection_labels=sorted({d.label for d in reliable.detections}) or None,
                ocr_snippets=[l.text for l in reliable.ocr_lines] or None)],
            provider_name=provider.provider_name, used_fallback=False)
    finally:
        provider._worker_busy = False
        provider._request_slot.release()
