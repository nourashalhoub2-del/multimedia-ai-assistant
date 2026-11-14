"""Character error rate and OCR fixture rendering (CPU, no Paddle)."""

from __future__ import annotations

import pytest

from app.schemas.evidence import BoundingBox, OcrLine
from app.services.vision.ocr_metrics import character_error_rate, normalize_for_cer, ocr_lines_to_text
from tests.fixtures.ocr_render import load_ocr_en_fixtures, render_ocr_case

pytest.importorskip("PIL")


@pytest.mark.parametrize(
    ("reference", "hypothesis", "expected"),
    [
        ("EXIT", "EXIT", 0.0),
        ("exit", "  Exit ", 0.0),
        ("EXIT", "EX1T", 0.25),
        ("EXIT", "", 1.0),
        ("", "NOISE", 1.0),
    ],
)
def test_character_error_rate(reference: str, hypothesis: str, expected: float) -> None:
    cer = character_error_rate(reference=reference, hypothesis=hypothesis)
    assert cer == pytest.approx(expected, abs=1e-9)


def test_cer_json_unit_examples_match_implementation() -> None:
    for row in load_ocr_en_fixtures()["cer_unit_examples"]:
        cer = character_error_rate(reference=row["reference"], hypothesis=row["hypothesis"])
        assert cer == pytest.approx(float(row["expected_cer"]), abs=1e-9), row


def test_normalize_for_cer_collapses_whitespace() -> None:
    assert normalize_for_cer("  ex\nit  ") == "EX IT"


def test_ocr_lines_to_text_joins_and_skips_blanks() -> None:
    bb = BoundingBox(x_min=0, y_min=0, x_max=1, y_max=1, coordinate_space="normalized_image")
    lines = [
        OcrLine(text="EXIT", confidence=0.9, bbox=bb),
        OcrLine(text="  ", confidence=0.5, bbox=bb),
        OcrLine(text="OPEN", confidence=0.8, bbox=bb),
    ]
    assert ocr_lines_to_text(lines) == "EXIT OPEN"


def test_fixture_manifest_renders_non_empty_pngs() -> None:
    for case in load_ocr_en_fixtures()["cases"]:
        if case.get("expect_empty"):
            png = render_ocr_case(case)
            assert len(png) > 100
            continue
        png = render_ocr_case(case)
        assert png[:8] == b"\x89PNG\r\n\x1a\n"


def test_imperfect_hypothesis_cer_is_measurable_without_paddle() -> None:
    """Documented imperfect OCR strings — does not claim model accuracy."""
    cer = character_error_rate(reference="PUSH", hypothesis="PUS")
    assert 0.0 < cer < 1.0
