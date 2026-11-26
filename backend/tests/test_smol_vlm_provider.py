"""SmolVlmProvider skeleton (Task 42). Not evidence of real SmolVLM inference."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.config import Settings
from app.core.exceptions import AppError
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.vlm.factory import create_vlm_provider
from app.services.vlm.mock_provider import MockVlmProvider
from app.services.vlm.smol_vlm_provider import (
    SmolVlmProvider,
    validate_smol_vlm_model_path,
    validate_question_text,
)
from tests.fixtures.evidence import SESSION_A, sample_evidence


def _fresh_frame(ocr_text: str = "EXIT") -> EvidenceFrame:
    return EvidenceFrame.from_frame_evidence(
        sample_evidence(ocr_text=ocr_text, captured_at=datetime.now(timezone.utc))
    )


def _context(question: str, *, frames: list[EvidenceFrame] | None = None) -> QuestionContext:
    return QuestionContext(
        session_id=SESSION_A,
        question_text=question,
        language="en",
        evidence_frames=frames or [],
    )


def test_validate_path_requires_existing_file(tmp_path: Path) -> None:
    weights = tmp_path / "smol"
    weights.mkdir()
    assert validate_smol_vlm_model_path(str(weights)) == weights.resolve()
    with pytest.raises(ValueError, match="does not exist"):
        validate_smol_vlm_model_path(str(tmp_path / "missing"))


def test_factory_rejects_local_smol_without_path() -> None:
    with pytest.raises(AppError, match="SMOL_VLM_MODEL_PATH"):
        # Explicit empty path: the opt-in real-model run exports SMOL_VLM_MODEL_PATH.
        create_vlm_provider(Settings(_env_file=None, VLM_PROVIDER="local_smol", SMOL_VLM_MODEL_PATH=""))


def test_factory_builds_local_smol(tmp_path: Path) -> None:
    directory = tmp_path / "smol"
    directory.mkdir()
    (directory / "config.json").write_text('{"model_type":"smolvlm"}', encoding="utf-8")
    (directory / "model.safetensors").write_bytes(b"placeholder")
    provider = create_vlm_provider(
        Settings(VLM_PROVIDER="local_smol", SMOL_VLM_MODEL_PATH=str(directory))
    )
    assert isinstance(provider, SmolVlmProvider)
    assert provider.provider_name == "local_smol"


def test_without_runtime_returns_honest_high_uncertainty(tmp_path: Path) -> None:
    marker = tmp_path / "model.safetensors"
    marker.write_bytes(b"placeholder")
    provider = SmolVlmProvider(marker)
    frame = _fresh_frame()
    draft = provider.generate_answer(_context("What does the sign say?", frames=[frame]))
    assert draft.provider_name == "local_smol"
    assert draft.uncertainty.level == "high"
    assert draft.used_fallback is True
    assert isinstance(MockVlmProvider().generate_answer(_context("What does the sign say?", frames=[frame])), object)
    assert "EXIT" in draft.answer_text
    assert draft.uncertainty.reason_code == "inference_failed"
    assert "Limited answer" in draft.answer_text


def test_stub_inferencer_cannot_invent_frame_ids(tmp_path: Path) -> None:
    marker = tmp_path / "model.safetensors"
    marker.write_bytes(b"x")
    frame = _fresh_frame()

    def _good(_ctx, sel, **kwargs):
        return ("Sign says EXIT.", [sel.frames[0].frame_id], "low")

    provider = SmolVlmProvider(marker, inferencer=_good)
    draft = provider.generate_answer(_context("What does the sign say?", frames=[frame]))
    assert draft.uncertainty.level == "low"
    assert draft.evidence_refs[0].frame_id == frame.frame_id

    def _bad(_ctx, sel, **kwargs):
        return ("Hallucinated.", [uuid4()], "low")

    provider_bad = SmolVlmProvider(marker, inferencer=_bad)
    draft_bad = provider_bad.generate_answer(_context("What does the sign say?", frames=[frame]))
    assert draft_bad.uncertainty.level == "high"
    assert draft_bad.evidence_refs == []


def test_safety_question_never_claims_safe(tmp_path: Path) -> None:
    marker = tmp_path / "model.safetensors"
    marker.write_bytes(b"x")
    frame = _fresh_frame()
    provider = SmolVlmProvider(marker, inferencer=lambda *a, **k: ("safe", [], "low"))
    draft = provider.generate_answer(_context("Is it safe to cross?", frames=[frame]))
    assert draft.uncertainty.level == "high"
    assert "can't judge" in draft.answer_text.lower()
    assert "rely on your cane" in draft.answer_text.lower()


def test_validate_question_text() -> None:
    assert validate_question_text("  hi  ") == "hi"
    with pytest.raises(ValueError):
        validate_question_text("   ")


def test_provider_uses_cached_rgb_for_inference(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import json

    directory = tmp_path / "smol"
    directory.mkdir()
    (directory / "config.json").write_text(json.dumps({"model_type": "smolvlm"}), encoding="utf-8")
    (directory / "model.safetensors").write_bytes(b"x")
    from app.services.vlm import smol_vlm_provider as mod
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm.smol_vlm_runtime import LoadedSmolVlm

    captured: dict = {}

    def _fake_load(_path, *, device="cpu"):
        return LoadedSmolVlm(processor=object(), model=object(), checkpoint_dir=directory)

    def _fake_run(_loaded, **kwargs):
        captured.update(kwargs)
        return "The sign says EXIT.", "medium"

    monkeypatch.setattr(mod, "load_smol_vlm", _fake_load)
    monkeypatch.setattr(mod, "run_smol_vlm_inference", _fake_run)
    cache = EphemeralVlmFrameCache()
    frame = _fresh_frame()
    cache.put(SESSION_A, frame.frame_id, b"\x22" * (16 * 16 * 3), 16, 16)
    # The same frame id in another session must never supply this question's image.
    cache.put(uuid4(), frame.frame_id, b"\xff" * (16 * 16 * 3), 16, 16)
    provider = SmolVlmProvider(directory, image_cache=cache)
    draft = provider.generate_answer(_context("What does the sign say?", frames=[frame]))
    assert captured["rgb"] == b"\x22" * (16 * 16 * 3)
    assert captured["question"] == "What does the sign say?"
    assert captured["ocr_snippets"] == ["EXIT"]
    assert captured["max_new_tokens"] == 32
    assert captured["timeout_seconds"] == 6
    assert draft.uncertainty.level == "medium"
    assert draft.evidence_refs[0].frame_id == frame.frame_id

    from app.schemas.questions import QuestionCreate
    from app.services.questions.question_service import QuestionService
    from app.services.storage.memory_store import MemoryStore

    store = MemoryStore()
    store.add_frame(sample_evidence(frame_id=frame.frame_id, captured_at=frame.captured_at))
    service = QuestionService(store=store, vlm=provider, settings=Settings(_env_file=None))
    request = QuestionCreate(session_id=SESSION_A, question_text="What does the sign say?", language="en")
    response = service.answer_question(request)
    assert response.uncertainty.reason_code == "model_answer"
    assert captured["question"] == request.question_text
    assert captured["rgb"] == b"\x22" * (16 * 16 * 3)
    assert response.evidence_refs[0].frame_id == frame.frame_id
    cache.forget_session(SESSION_A)
    captured.clear()
    response = service.answer_question(request)
    assert not captured  # Never substitute another session's image.
    assert response.uncertainty.reason_code == "vlm_unavailable"
    assert "EXIT" in response.answer_text
    assert "Limited answer" in response.answer_text


@pytest.mark.parametrize("error,reason", [
    (TimeoutError("timeout"), "inference_timeout"),
    (RuntimeError("generation failed"), "inference_failed"),
])
def test_runtime_failure_preserves_grounded_ocr(tmp_path, error, reason):
    def failing(*args, **kwargs):
        raise error

    provider = SmolVlmProvider(tmp_path, inferencer=failing)
    frame = _fresh_frame()
    draft = provider.generate_answer(_context("What does the sign say?", frames=[frame]))
    assert draft.used_fallback is True
    assert draft.uncertainty.level == "high"
    assert draft.uncertainty.reason_code == reason
    assert "EXIT" in draft.answer_text
    assert "Limited answer" in draft.answer_text
    assert draft.evidence_refs[0].frame_id == frame.frame_id
