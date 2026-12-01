"""Door questions use recent candidate crops, independently of generic quality gates."""
from app.schemas.evidence import EvidenceRef, Uncertainty
from app.schemas.vlm import VlmAnswerDraft
from app.services.alerts.door import DoorAssessment
from app.services.grounding.labels import position

# The blur caveat is only for truly blurry views. Phone logs: normal scenes
# vision_sharpness median 0.01-0.35, dark/blocked 0.0004-0.0015.
TRULY_BLURRY_SHARPNESS = 0.008


def door_view_is_blurry(frames, max_sharpness: float = TRULY_BLURRY_SHARPNESS) -> bool:
    """Judge the sharpest recent frame, not just the one that happened to be chosen."""
    values = [f.sharpness for f in frames if f.sharpness is not None]
    if values:
        return max(values) < max_sharpness
    return bool(frames) and all("image_blurry" in f.quality_issues for f in frames)


def answer_door_state(context, now, assessment=None, threshold_for=lambda label: 0.0):
    ar = context.language == "ar"
    candidates = sorted((f for f in context.evidence_frames
        if 0 <= (now-f.captured_at).total_seconds() <= 5
        and f.detection_status in (None, "ok")), key=lambda f: f.captured_at, reverse=True)
    # A newer empty capture does not erase a recent candidate. Cite its original
    # timestamp and position; this question-only fallback never emits an event.
    chosen = next(((f, max(doors, key=lambda d: d.confidence)) for f in candidates
        if (doors := [d for d in f.detections
            if d.label.strip().lower() in {"door", "closed door", "open door"}
            and d.confidence >= threshold_for(d.label.strip().lower())])), None)
    refs = []
    state = "absent"
    if chosen:
        frame, detection = chosen
        result = DoorAssessment("unsure")
        if assessment is not None:
            result = assessment(context.session_id, frame.captured_at, detection.bbox)
        state = result.state
        refs = [EvidenceRef(frame_id=frame.frame_id, captured_at=frame.captured_at,
                            detection_labels=[detection.label])]
    sentences = {
        "closed": ("The door looks closed.", "يبدو أن الباب مغلق."),
        "open": ("The door looks open.", "يبدو أن الباب مفتوح."),
        "unsure": ("I can see a door, but I can't tell if it is open or closed.",
                   "أرى باباً، لكن لا أستطيع معرفة إن كان مفتوحاً أم مغلقاً."),
        "absent": ("I don't see a door right now.", "لا أرى باباً الآن."),
    }
    text = sentences[state][int(ar)]
    if chosen:
        locations = {"left": ("on the left", "على اليسار"),
                     "middle": ("in the centre", "في الوسط"),
                     "right": ("on the right", "على اليمين")}
        location = locations[position(detection.bbox)][int(ar)]
        text += (f" الباب {location}." if ar else f" It is {location}.")
        recent_doors = [f for f in candidates if any(
            d.label.strip().lower() in {"door", "closed door", "open door"} for d in f.detections)]
        if door_view_is_blurry(recent_doors or [frame]):
            text += " الصورة غير واضحة قليلاً." if ar else " The image is a bit blurry."
    return VlmAnswerDraft(answer_text=text, language=context.language,
        uncertainty=Uncertainty(level="high" if state in ("unsure", "absent") else "low",
                                reason_code="door_state_" + state, message=text),
        evidence_refs=refs, provider_name="grounded")
