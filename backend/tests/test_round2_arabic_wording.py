"""Round 2 (B6): short, grammatical Arabic answers (counts, durations, no English)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.schemas.evidence import BoundingBox, ObjectDetection, OcrLine
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.grounding.arabic import arabic_count, arabic_duration, arabic_window, number_word
from app.services.grounding.labels import AR_LABELS, display_label
from app.services.questions.historical_text_wording import relative_time
from app.services.vlm.grounded_provider import T, GroundedTemplateProvider

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
LEFT = BoundingBox(x_min=0.0, y_min=0.2, x_max=0.2, y_max=0.8)
MID = BoundingBox(x_min=0.4, y_min=0.2, x_max=0.6, y_max=0.8)
RIGHT = BoundingBox(x_min=0.8, y_min=0.2, x_max=1.0, y_max=0.8)
LATIN = re.compile(r"[A-Za-z]")


def frame(age, *detections, ocr=()):
    return EvidenceFrame(frame_id=uuid4(), captured_at=NOW - timedelta(seconds=age),
                         detections=list(detections), detection_status="ok", ocr_status="ok",
                         ocr_lines=[OcrLine(text=t, confidence=0.95, bbox=MID) for t in ocr])


def det(label, box=MID, confidence=0.9):
    return ObjectDetection(label=label, confidence=confidence, bbox=box)


def ask(question, frames):
    return GroundedTemplateProvider(clock=lambda: NOW).generate_answer(QuestionContext(
        session_id=uuid4(), language="ar", question_text=question, evidence_frames=frames)).answer_text


@pytest.mark.parametrize("label, n, expected", [
    ("door", 1, "باب واحد"),
    ("dining table", 1, "طاولة واحدة"),
    ("chair", 2, "كرسيان"),
    ("dining table", 2, "طاولتان"),
    ("chair", 3, "ثلاثة كراسٍ"),
    ("dining table", 3, "ثلاث طاولات"),
    ("person", 5, "خمسة أشخاص"),
    ("bottle", 4, "أربع زجاجات"),
    ("cup", 10, "عشرة أكواب"),
    ("laptop", 2, "حاسوبان محمولان"),
    ("chair", 12, "12 من الكراسي"),
])
def test_counted_phrases_agree_in_gender_and_number(label, n, expected) -> None:
    assert arabic_count(label, n, display_label(label, "ar")) == expected


def test_number_words_follow_the_counted_noun() -> None:
    assert (number_word(1, "m"), number_word(2, "m"), number_word(3, "m")) == ("واحد", "اثنان", "ثلاثة")
    assert (number_word(1, "f"), number_word(2, "f"), number_word(3, "f")) == ("واحدة", "اثنتان", "ثلاث")


@pytest.mark.parametrize("seconds, expected", [
    (0, "لحظات"), (2, "ثانيتين"), (3, "3 ثوانٍ"), (10, "10 ثوانٍ"), (11, "11 ثانية"),
    (130, "دقيقتين"), (300, "5 دقائق"), (900, "15 دقيقة"),
])
def test_durations_agree(seconds, expected) -> None:
    assert arabic_duration(seconds) == expected


def test_windows_and_relative_time_agree() -> None:
    assert arabic_window(300) == "5 دقائق" and arabic_window(120) == "دقيقتين"
    assert relative_time(5, True) == "قبل نحو 5 ثوانٍ"
    assert relative_time(900, True) == "قبل نحو 15 دقيقة"


def test_count_answer_uses_words_not_brackets() -> None:
    text = ask("كم كرسي أمامي؟", [frame(2, det("chair", LEFT), det("chair", LEFT), det("chair", RIGHT))])
    assert text.startswith("في صورة الكاميرا قبل ثانيتين: ثلاثة كراسٍ")
    assert "اثنان على اليسار وواحد على اليمين" in text
    assert "(" not in text and not LATIN.search(text)


def test_scene_answer_is_short_and_natural() -> None:
    text = ask("ماذا أمامي؟", [frame(3, det("chair", LEFT), det("chair", LEFT), det("dining table", MID))])
    assert text == "في صورة الكاميرا قبل 3 ثوانٍ: كرسيان على اليسار وطاولة في الوسط."


def test_history_answers_avoid_case_errors() -> None:
    found = ask("هل رأيت حاسوباً سابقاً؟", [frame(1), frame(130, det("laptop"))])
    assert found.startswith("نعم، كان هناك حاسوب محمول قبل دقيقتين.")
    missing = ask("هل يوجد كوب؟", [frame(1, det("chair"))])
    assert missing.startswith("لا أرى أي كوب الآن.")
    assert missing.count("قد ") == 1  # one hedge, not two


def test_no_english_left_in_arabic_templates() -> None:
    for key, text in T["ar"].items():
        assert not LATIN.search(text.replace("{", "").replace("}", "").translate(
            str.maketrans("", "", "abcdefghijklmnopqrstuvwxyz_"))), key
    for label in AR_LABELS:
        assert not LATIN.search(display_label(label, "ar")), label
