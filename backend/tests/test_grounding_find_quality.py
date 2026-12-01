"""Grounded QA: counts, positions, object queries (en/ar), quality-aware answers.

Deterministic logic over evidence; no model. Every claim must map to a cited
detection or OCR line, and absence is never stated as fact.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.schemas.evidence import BoundingBox, ObjectDetection, OcrLine
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.grounding.intent import classify_with_target
from app.services.grounding.labels import describe_group, find_requested_label, plural
from app.services.vlm.grounded_provider import GroundedTemplateProvider

NOW = datetime(2026, 11, 10, 2, 0, tzinfo=timezone.utc)
SID = UUID("6f1c5b0e-4a7d-4c1a-9b2e-0d3f8a6c1e22")
LEFT = BoundingBox(x_min=0.0, y_min=0.2, x_max=0.2, y_max=0.6)
MIDDLE = BoundingBox(x_min=0.4, y_min=0.2, x_max=0.6, y_max=0.6)
RIGHT = BoundingBox(x_min=0.8, y_min=0.2, x_max=1.0, y_max=0.6)


def det(label, box=MIDDLE, conf=0.9):
    return ObjectDetection(label=label, confidence=conf, bbox=box)


def frame(seconds_ago, dets=(), lines=(), det_status="ok", ocr_status="ok", quality=()):
    return EvidenceFrame(
        frame_id=uuid4(),
        captured_at=NOW - timedelta(seconds=seconds_ago),
        detections=list(dets),
        ocr_lines=list(lines),
        detection_status=det_status,
        ocr_status=ocr_status,
        quality_issues=list(quality),
    )


def ask(question, frames, language="en"):
    ctx = QuestionContext(session_id=SID, question_text=question, language=language, evidence_frames=frames)
    return GroundedTemplateProvider(clock=lambda: NOW).generate_answer(ctx)


# ----- vocabulary -------------------------------------------------------------------------


def test_plurals_and_groups() -> None:
    assert plural("person") == "people" and plural("bus") == "buses" and plural("chair") == "chairs"
    assert describe_group("chair", 2, "right", "en") == "2 chairs on the right"
    assert describe_group("apple", 1, "left", "en") == "an apple on the left"
    assert describe_group("chair", 2, "right", "ar") == "كرسيان على اليمين"
    assert describe_group("dining table", 3, "left", "ar") == "ثلاث طاولات على اليسار"
    assert describe_group("chair", 3, "left", "ar") == "ثلاثة كراسٍ على اليسار"


@pytest.mark.parametrize(
    "question, label",
    [
        ("is there a stop sign?", "stop sign"),
        ("where are the people", "person"),
        ("can you see my phone", "cell phone"),
        ("هل يوجد كرسي؟", "chair"),
        ("أين الباب", "door"),
        ("هل ترى سيارة", "car"),
        ("what is the weather", None),
        ("is there a chairman", None),  # whole words only
    ],
)
def test_label_matching(question, label) -> None:
    assert find_requested_label(question.lower(), {"chair", "door"}) == label


def test_find_intent_needs_a_known_label() -> None:
    assert classify_with_target("Is there a chair?", {"chair"}) == ("find", "chair")
    assert classify_with_target("Is there any text?", set())[0] == "text_presence"
    assert classify_with_target("Is it safe to cross the road?", set()) == ("safety", None)
    assert classify_with_target("When did you see the dog?", set()) == ("history", "dog")


# ----- scene: counts and positions ---------------------------------------------------------


def test_scene_groups_counts_and_positions() -> None:
    f = frame(2, [det("chair", RIGHT), det("chair", RIGHT, 0.8), det("person", LEFT)])
    draft = ask("What is in front of me?", [f])
    assert draft.answer_text == (
        "I can see 2 chairs on the right and a person on the left (camera view from 2 seconds ago)."
    )


# ----- find ---------------------------------------------------------------------------------


def test_find_present_object() -> None:
    draft = ask("Is there a chair?", [frame(1, [det("chair", LEFT)])])
    assert draft.answer_text.startswith("Yes, I can see a chair on the left")
    assert draft.uncertainty.level == "low" and draft.evidence_refs[0].detection_labels == ["chair"]


def test_find_absent_never_claims_absence_as_fact() -> None:
    draft = ask("Is there a dog?", [frame(1, [det("chair")])])
    assert "don't detect a dog" in draft.answer_text and "may still be there" in draft.answer_text
    assert "Yes" not in draft.answer_text and "dog" not in (draft.evidence_refs[0].detection_labels or [])
    assert draft.uncertainty.reason_code == "object_not_detected" and draft.uncertainty.level == "medium"


def test_find_uses_earlier_sighting() -> None:
    current = frame(2, [det("chair")])
    earlier = frame(180, [det("door", RIGHT)])
    draft = ask("Where is the door?", [current, earlier])
    assert draft.answer_text == (
        "I don't detect a door in the current view. I last saw one 3 minutes ago, on the right of the view."
    )
    assert {r.frame_id for r in draft.evidence_refs} == {current.frame_id, earlier.frame_id}


def test_find_without_current_view_is_high_uncertainty() -> None:
    draft = ask("where is the door", [frame(300, [det("door", LEFT)])])
    assert draft.uncertainty.level == "high" and "last saw a door 5 minutes ago" in draft.answer_text


def test_find_when_detector_did_not_run() -> None:
    draft = ask("Is there a chair?", [frame(1, det_status="unavailable")])
    assert draft.uncertainty.reason_code == "detection_unavailable"


def test_find_in_arabic() -> None:
    draft = ask("هل يوجد كرسي؟", [frame(1, [det("chair", RIGHT)])], language="ar")
    assert draft.answer_text.startswith("نعم، في صورة الكاميرا قبل")
    assert "كرسي على اليمين" in draft.answer_text
    absent = ask("أين الباب؟", [frame(1, [det("chair")])], language="ar")
    assert absent.answer_text.startswith("لا أرى أي باب الآن")
    assert "door" not in absent.answer_text


# ----- quality -------------------------------------------------------------------------------


def test_dark_frame_without_text_is_not_reported_as_no_text() -> None:
    draft = ask("Read the sign", [frame(1, quality=["image_too_dark"])])
    assert draft.uncertainty.reason_code == "image_too_dark" and draft.uncertainty.level == "high"
    assert "too dark" in draft.answer_text and "don't see any readable text" not in draft.answer_text


def test_blurry_frame_with_objects_adds_caveat() -> None:
    draft = ask("What is in front of me?", [frame(1, [det("chair")], quality=["image_blurry"])])
    assert draft.answer_text.endswith("The image is a bit blurry.")
    assert draft.uncertainty.level == "medium"


def test_dark_frame_without_objects_in_arabic() -> None:
    draft = ask("ماذا أمامي؟", [frame(1, quality=["image_too_dark"])], language="ar")
    assert "مظلمة" in draft.answer_text and draft.uncertainty.level == "high"


# ----- history and reading order ------------------------------------------------------------------


def test_history_filtered_by_target() -> None:
    frames = [frame(2), frame(120, [det("dog"), det("cat")]), frame(240, [det("car")])]
    draft = ask("When did you see the dog?", frames)
    assert "dog" in draft.answer_text and "(2 minutes ago)" in draft.answer_text
    assert "cat" not in draft.answer_text and "car" not in draft.answer_text


def test_read_text_keeps_reading_order() -> None:
    lines = [
        OcrLine(text="EXIT", confidence=0.7, bbox=BoundingBox(x_min=0.1, y_min=0.1, x_max=0.4, y_max=0.2)),
        OcrLine(text="Platform 2", confidence=0.95, bbox=BoundingBox(x_min=0.1, y_min=0.5, x_max=0.6, y_max=0.6)),
    ]
    draft = ask("Read the sign", [frame(1, lines=lines)])
    assert draft.answer_text == 'The text reads: "EXIT", "Platform 2".'


def test_read_text_reads_single_letters_and_skips_low_confidence() -> None:
    lines = [
        OcrLine(text=text, confidence=confidence, bbox=BoundingBox(
            x_min=0.1, y_min=0.1 + index * 0.1, x_max=0.8, y_max=0.15 + index * 0.1
        ))
        for index, (text, confidence) in enumerate([
            ("First", 0.9), ("Second", 0.8), ("x", 0.99), ("faint", 0.4), ("Fourth", 0.7)
        ])
    ]
    draft = ask("what does it say", [frame(1, lines=lines)])
    assert draft.answer_text == 'The text reads: "First", "Second", "x", "Fourth".'
