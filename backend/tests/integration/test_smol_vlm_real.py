"""Opt-in real SmolVLM inference (requires local weights + transformers)."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from app.services.vlm.smol_vlm_runtime import validate_smol_vlm_checkpoint
from app.schemas.vlm import EvidenceFrame, QuestionContext
from tests.fixtures.evidence import SESSION_A, sample_evidence

pytestmark = pytest.mark.integration


def _require_weights() -> Path:
    if not os.environ.get("VIEWSENSE_REAL_SMOL_VLM", "").strip():
        pytest.skip("Set VIEWSENSE_REAL_SMOL_VLM=1 to run real SmolVLM inference")
    raw = os.environ.get("SMOL_VLM_MODEL_PATH", "").strip()
    if not raw:
        pytest.skip("SMOL_VLM_MODEL_PATH is required for real SmolVLM test")
    path = validate_smol_vlm_checkpoint(Path(raw))
    pytest.importorskip("transformers")
    return path


def test_real_smol_vlm_answers_from_local_image() -> None:
    weights = _require_weights()
    img = Image.new("RGB", (64, 64), color=(200, 40, 40))
    rgb = img.tobytes()
    frame_id = uuid4()
    cache = EphemeralVlmFrameCache()
    cache.put(SESSION_A, frame_id, rgb, 64, 64)
    evidence = sample_evidence(
        frame_id=frame_id,
        ocr_text="TEST",
        captured_at=datetime.now(timezone.utc),
    )
    frame = EvidenceFrame.from_frame_evidence(evidence)
    provider = SmolVlmProvider(weights, image_cache=cache, max_new_tokens=48, timeout_seconds=90.0)
    try:
        draft = provider.generate_answer(
            QuestionContext(
                session_id=SESSION_A,
                question_text="What is the dominant color in the image?",
                language="en",
                evidence_frames=[frame],
            )
        )
    finally:
        provider.close()
    assert draft.provider_name == "local_smol"
    assert draft.used_fallback is False
    assert draft.answer_text.strip()
    assert draft.evidence_refs and draft.evidence_refs[0].frame_id == frame_id
