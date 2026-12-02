"""Historical confidence tiers; scores from repeated captures are never combined."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.schemas.evidence import BoundingBox, ObjectDetection
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.grounding.labels import AR_LABELS, AR_DISPLAY_EXTRA, display_label
from app.services.grounding.evidence import select_evidence
from app.services.vlm.grounded_provider import GroundedTemplateProvider

NOW = datetime(2026, 11, 28, 15, tzinfo=timezone.utc)


def frame(label="book", confidence=0.407307, *, age=69, quality=(), status="ok"):
    return EvidenceFrame(frame_id=uuid4(), captured_at=NOW-timedelta(seconds=age),
        detections=[ObjectDetection(label=label, confidence=confidence,
            bbox=BoundingBox(x_min=0, y_min=0, x_max=1, y_max=1))],
        detection_status=status, quality_issues=list(quality))


def ask(frames, *, label="book", language="en", explicit_target=False):
    name = display_label(label, language)
    context = QuestionContext(session_id=uuid4(), evidence_frames=frames, language=language,
        question_text=f"Did you see a {label} before?" if language == "en" else f"هل رأيت {name} سابقاً؟")
    provider = GroundedTemplateProvider(clock=lambda: NOW)
    if explicit_target:
        # Exercise every label's confidence policy and localized phrasing with
        # an already-resolved target, independently of existing query aliases.
        return provider.answer_from_selection(context,
            select_evidence(frames, intent="history", now=NOW), target=label)
    return provider.generate_answer(context)


@pytest.mark.parametrize("label", sorted(set(AR_LABELS) | set(AR_DISPLAY_EXTRA)))
@pytest.mark.parametrize("language", ["en", "ar"])
def test_possible_history_for_supported_labels(label, language):
    ev = frame(label)
    answer = ask([ev, frame("chair", age=1, quality=["image_too_dark"])],
                 label=label, language=language, explicit_target=True)
    assert answer.uncertainty.reason_code == "historical_object_possible"
    assert answer.uncertainty.level == "high"
    assert answer.answer_text.startswith("I may have seen" if language == "en" else "ربما كان هناك")
    assert ("can't confirm" if language == "en" else "لا أستطيع التأكيد") in answer.answer_text
    assert [r.frame_id for r in answer.evidence_refs] == [ev.frame_id]


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("confidence,reason", [
    (0.2, "historical_presence_uncertain"), (0.349999, "historical_presence_uncertain"),
    (0.35, "historical_object_possible"), (0.699999, "historical_object_possible"),
    (0.70, "historical_object_seen"), (0.9, "historical_object_seen"),
])
def test_confidence_boundaries(language, confidence, reason):
    answer = ask([frame(confidence=confidence)], language=language)
    assert answer.uncertainty.reason_code == reason
    assert bool(answer.evidence_refs) == (confidence >= 0.35)
    if confidence >= 0.70:
        assert answer.answer_text.startswith("Yes," if language == "en" else "نعم")


@pytest.mark.parametrize("quality,status", [
    (["image_too_dark"], "ok"), (["image_blurry"], "ok"), ([], "failed"), ([], "skipped"),
])
@pytest.mark.parametrize("confidence", [0.407307, 0.9])
def test_bad_evidence_never_becomes_possible(quality, status, confidence):
    answer = ask([frame(confidence=confidence, quality=quality, status=status)])
    assert answer.uncertainty.reason_code == "historical_presence_uncertain"
    assert not answer.evidence_refs


@pytest.mark.parametrize("mode", ["same_frame", "same_capture", "same_id", "distinct_captures"])
def test_repetitions_never_upgrade_confidence(mode):
    original = frame()
    if mode == "same_frame":
        frames = [original] * 20
    else:
        frames = [original.model_copy(update={
            "frame_id": original.frame_id if mode == "same_id" else uuid4(),
            "captured_at": original.captured_at if mode == "same_capture" else NOW-timedelta(seconds=30+i),
        }) for i in range(20)]
    answer = ask(frames)
    assert answer.uncertainty.reason_code == "historical_object_possible"
    assert answer.uncertainty.level == "high" and len(answer.evidence_refs) == 1


def test_strong_match_wins_and_possible_uses_best_single_score():
    weak, better = frame(), frame(confidence=.6, age=100)
    assert ask([weak, better]).evidence_refs[0].frame_id == better.frame_id
    strong = frame(confidence=.7, age=120)
    answer = ask([weak, better, strong])
    assert answer.uncertainty.reason_code == "historical_object_seen"
    assert answer.evidence_refs[0].frame_id == strong.frame_id


def test_absence_current_only_and_stale_do_not_become_possible():
    assert ask([frame("chair")]).uncertainty.reason_code == "historical_object_not_detected"
    for frames in ([], [frame(age=1)], [frame(age=1801)]):
        answer = ask(frames)
        assert answer.uncertainty.reason_code == "historical_presence_uncertain"
        assert not answer.evidence_refs
