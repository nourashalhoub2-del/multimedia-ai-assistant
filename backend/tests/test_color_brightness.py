from __future__ import annotations

import pytest
from datetime import datetime, timezone
from uuid import uuid4

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from app.services.vision.color_brightness import analyze_central_region, describe_appearance
from app.services.vlm.mock_provider import MockVlmProvider


def solid(rgb: tuple[int, int, int], width: int = 40, height: int = 40) -> bytes:
    return bytes(rgb) * width * height


@pytest.mark.parametrize(
    ("rgb", "color"),
    [
        ((220, 20, 20), "red"),
        ((245, 140, 20), "orange"),
        ((240, 220, 20), "yellow"),
        ((20, 180, 60), "green"),
        ((20, 80, 220), "blue"),
        ((130, 40, 170), "purple"),
        ((240, 150, 190), "pink"),
        ((100, 60, 20), "brown"),
        ((5, 5, 5), "black"),
        ((245, 245, 245), "white"),
        ((120, 120, 120), "grey"),
    ],
)
def test_simple_colour_names_from_synthetic_pixels(rgb, color) -> None:
    assert analyze_central_region(solid(rgb), 40, 40).primary_color == color


@pytest.mark.parametrize(
    ("value", "level"),
    [(10, "very dark"), (60, "dark"), (140, "normal"), (230, "bright")],
)
def test_brightness_levels_from_synthetic_pixels(value, level) -> None:
    assert analyze_central_region(solid((value, value, value)), 40, 40).brightness == level


def test_mixed_central_region_reports_second_colour_with_uncertainty() -> None:
    width = height = 40
    pixels = bytearray(solid((20, 80, 220), width, height))
    for y in range(10, 30):
        for x in range(20, 30):
            offset = (y * width + x) * 3
            pixels[offset : offset + 3] = bytes((245, 245, 245))
    result = analyze_central_region(bytes(pixels), width, height)
    assert (result.primary_color, result.secondary_color, result.mixed) == ("blue", "white", True)
    assert describe_appearance(result, "what colour is this") == "Mostly blue, with some white."


def test_brightness_question_uses_luminance_answer() -> None:
    result = analyze_central_region(solid((30, 30, 30)), 40, 40)
    assert describe_appearance(result, "is it dark here") == "The brightness is very dark."


def test_voice_question_route_uses_pixel_appearance_callback() -> None:
    session_id, frame_id = uuid4(), uuid4()
    appearance = analyze_central_region(solid((20, 80, 220)), 40, 40)
    service = QuestionService(
        store=MemoryStore(),
        vlm=MockVlmProvider(),
        settings=Settings(),
        analyze_current_frame=lambda requested: (
            frame_id,
            datetime(2026, 11, 21, tzinfo=timezone.utc),
            appearance,
        ) if requested == session_id else None,
    )
    answer = service.answer_question(QuestionCreate(
        session_id=session_id,
        question_text="what colour is this",
        language="en",
    ))
    assert answer.answer_text == "The centre is blue."
    assert answer.evidence_refs[0].frame_id == frame_id
