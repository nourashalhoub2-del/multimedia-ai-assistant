"""Shared helpers for opt-in real PaddleOCR tests (isolated venv + local model dirs)."""

from __future__ import annotations

import os

import pytest

from tests.fixtures.ocr_render import load_ocr_en_fixtures, render_fixture_by_id, render_ocr_case


def ocr_env_ready() -> bool:
    return bool(os.environ.get("VIEWSENSE_REAL_OCR_DET_DIR") and os.environ.get("VIEWSENSE_REAL_OCR_REC_DIR"))


def require_real_ocr() -> None:
    pytest.importorskip("paddleocr")
    if not ocr_env_ready():
        pytest.skip("VIEWSENSE_REAL_OCR_DET_DIR and VIEWSENSE_REAL_OCR_REC_DIR not set")
    os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")


def build_paddle_engine():
    from app.services.vision.adapters import PaddleOcrEngine

    textline = os.environ.get("VIEWSENSE_REAL_OCR_TEXTLINE_DIR", "") or None
    return PaddleOcrEngine(
        language="en",
        det_model_dir=os.environ["VIEWSENSE_REAL_OCR_DET_DIR"],
        rec_model_dir=os.environ["VIEWSENSE_REAL_OCR_REC_DIR"],
        textline_orientation_model_dir=textline,
        enable_mkldnn=False,
    )


__all__ = [
    "build_paddle_engine",
    "load_ocr_en_fixtures",
    "ocr_env_ready",
    "render_fixture_by_id",
    "render_ocr_case",
    "require_real_ocr",
]
