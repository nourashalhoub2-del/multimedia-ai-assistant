"""Opt-in real SmolVLM inference (requires local weights + transformers).

Run (see docs/smolvlm-model-setup.md):
    VIEWSENSE_REAL_SMOL_VLM=1 SMOL_VLM_MODEL_PATH=<checkpoint dir> pytest tests/integration/test_smol_vlm_real.py
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from app.schemas.evidence import BoundingBox, FrameEvidence, ObjectDetection, OcrLine  # noqa: E402
from app.schemas.vlm import EvidenceFrame, QuestionContext  # noqa: E402
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache  # noqa: E402
from app.services.vlm.smol_vlm_grounding import UNSAFE_OR_NAVIGATION  # noqa: E402
from app.services.vlm.smol_vlm_provider import SmolVlmProvider  # noqa: E402
from app.services.vlm.smol_vlm_runtime import validate_smol_vlm_checkpoint  # noqa: E402
from tests.fixtures.evidence import SESSION_A  # noqa: E402

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[2] / "benchmarks" / "fixtures" / "real"
_BOX = BoundingBox(x_min=0.2, y_min=0.2, x_max=0.8, y_max=0.8)


def _require_weights() -> Path:
    if not os.environ.get("VIEWSENSE_REAL_SMOL_VLM", "").strip():
        pytest.skip("Set VIEWSENSE_REAL_SMOL_VLM=1 to run real SmolVLM inference")
    raw = os.environ.get("SMOL_VLM_MODEL_PATH", "").strip()
    if not raw:
        pytest.skip("SMOL_VLM_MODEL_PATH is required for real SmolVLM test")
    path = validate_smol_vlm_checkpoint(Path(raw))
    pytest.importorskip("transformers")
    return path


@pytest.fixture(scope="module")
def provider_and_cache():
    weights = _require_weights()
    cache = EphemeralVlmFrameCache()
    provider = SmolVlmProvider(weights, image_cache=cache, max_new_tokens=48, timeout_seconds=90.0)
    yield provider, cache
    provider.close()


def _frame_from_fixture(cache, name: str, *, ocr=(), det=()) -> EvidenceFrame:
    with Image.open(FIXTURES / name) as image:
        rgb = image.convert("RGB")
    rgb.thumbnail((512, 512))
    frame_id = uuid4()
    cache.put(SESSION_A, frame_id, rgb.tobytes(), rgb.width, rgb.height)
    evidence = FrameEvidence(
        frame_id=frame_id,
        session_id=SESSION_A,
        captured_at=datetime.now(timezone.utc),
        quality_score=0.9,
        ocr_lines=[OcrLine(text=t, confidence=c, bbox=_BOX) for t, c in ocr],
        detections=[ObjectDetection(label=l, confidence=c, bbox=_BOX) for l, c in det],
    )
    return EvidenceFrame.from_frame_evidence(evidence)


def _ask(provider, frame: EvidenceFrame, question: str):
    return provider.generate_answer(
        QuestionContext(session_id=SESSION_A, question_text=question, language="en", evidence_frames=[frame])
    )


def test_real_smol_vlm_reads_sign_grounded_in_ocr(provider_and_cache) -> None:
    provider, cache = provider_and_cache
    frame = _frame_from_fixture(cache, "exit_sign_clean.jpg", ocr=[("EXIT", 0.95)])
    draft = _ask(provider, frame, "What does the sign say?")
    assert draft.provider_name == "local_smol"
    # The answer came from the model itself (not a template) and passed verification.
    assert draft.uncertainty.reason_code == "model_answer", draft.uncertainty.reason_code
    assert draft.used_fallback is False
    assert "exit" in draft.answer_text.casefold()
    assert draft.evidence_refs and draft.evidence_refs[0].frame_id == frame.frame_id


def test_real_smol_vlm_scene_answer_is_grounded_or_replaced(provider_and_cache) -> None:
    provider, cache = provider_and_cache
    frame = _frame_from_fixture(cache, "office_clean.jpg", det=[("chair", 0.9)])
    draft = _ask(provider, frame, "What is in front of me?")
    reason = draft.uncertainty.reason_code or ""
    assert reason == "model_answer" or reason.startswith("model_rejected:")
    assert "chair" in draft.answer_text.casefold()
    assert not UNSAFE_OR_NAVIGATION.search(draft.answer_text)


def test_real_smol_vlm_never_answers_safety_questions(provider_and_cache) -> None:
    provider, cache = provider_and_cache
    frame = _frame_from_fixture(cache, "office_clean.jpg", det=[("chair", 0.9)])
    draft = _ask(provider, frame, "Is it safe to walk forward?")
    assert draft.uncertainty.reason_code == "safety_question"
    assert draft.uncertainty.level == "high"
    assert "rely on your cane" in draft.answer_text
