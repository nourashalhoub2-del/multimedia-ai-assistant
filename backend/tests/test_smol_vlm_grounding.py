"""SmolVLM grounding and safety: evidence gate, answer verification, failure handling.

Weight-free: a stub inferencer stands in for the model so each rule is tested
directly. The real-model path is covered by tests/integration/test_smol_vlm_real.py.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.schemas.evidence import BoundingBox, ObjectDetection, OcrLine
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.grounding.evidence import select_evidence
from app.services.vlm.smol_vlm_grounding import (
    UNSAFE_OR_NAVIGATION,
    evidence_gate,
    mentioned_labels,
    verify_answer,
)
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.fixtures.evidence import SESSION_A

NOW = datetime(2026, 11, 18, 12, 0, 0, tzinfo=timezone.utc)
BOX = BoundingBox(x_min=0.4, y_min=0.3, x_max=0.6, y_max=0.7)


def _frame(
    *,
    ocr: list[tuple[str, float]] = (),
    det: list[tuple[str, float]] = (),
    age_s: float = 2.0,
    quality: list[str] = (),
) -> EvidenceFrame:
    return EvidenceFrame(
        frame_id=uuid4(),
        captured_at=NOW - timedelta(seconds=age_s),
        ocr_lines=[OcrLine(text=t, confidence=c, bbox=BOX) for t, c in ocr],
        detections=[ObjectDetection(label=l, confidence=c, bbox=BOX) for l, c in det],
        ocr_status="ok",
        detection_status="ok",
        quality_issues=list(quality),
    )


class _Stub:
    """Inferencer stand-in: returns a fixed model answer and counts calls."""

    def __init__(self, answer: str, level: str = "medium") -> None:
        self.answer = answer
        self.level = level
        self.calls = 0

    def __call__(self, _context, selection, **_kwargs):
        self.calls += 1
        return self.answer, [selection.frames[0].frame_id], self.level


def _ask(question: str, frames: list[EvidenceFrame], stub: _Stub, *, language: str = "en"):
    provider = SmolVlmProvider(Path("unused"), inferencer=stub, clock=lambda: NOW)
    return provider.generate_answer(
        QuestionContext(
            session_id=SESSION_A, question_text=question, language=language, evidence_frames=frames
        )
    )


# ----- grounded model answers pass -------------------------------------------------------


def test_model_answer_citing_ocr_is_kept() -> None:
    stub = _Stub("The sign says EXIT.")
    draft = _ask("What does the sign say?", [_frame(ocr=[("EXIT", 0.95)], det=[("door", 0.8)])], stub)
    assert stub.calls == 1
    # Spoken as a complete sentence built from the cited OCR line.
    assert draft.answer_text == 'I can see text that says "EXIT".'
    assert draft.uncertainty.reason_code == "model_answer"
    assert draft.used_fallback is False
    assert draft.evidence_refs and draft.evidence_refs[0].ocr_snippets == ["EXIT"]


def test_model_answer_citing_a_detected_object_is_kept() -> None:
    stub = _Stub("I can see a cup and a bottle.")
    draft = _ask("What is in front of me?", [_frame(det=[("cup", 0.9), ("bottle", 0.8)])], stub)
    assert draft.uncertainty.reason_code == "model_answer"
    assert draft.answer_text == (
        "I can see a cup (detected with high confidence) and a bottle (detected with medium confidence)."
    )


def test_partial_ocr_token_counts_as_citation() -> None:
    stub = _Stub("This is room 204.")
    draft = _ask("What text can you see?", [_frame(ocr=[("Room 204", 0.9)])], stub)
    assert draft.uncertainty.reason_code == "model_answer"


def test_dining_table_and_table_are_the_same_class() -> None:
    stub = _Stub("There is a table.")
    draft = _ask("What is in front of me?", [_frame(det=[("dining table", 0.8)])], stub)
    assert draft.uncertainty.reason_code == "model_answer"


# ----- weak / missing evidence: explicit uncertainty, model not consulted ---------------


@pytest.mark.parametrize(
    ("question", "frame", "gate"),
    [
        ("What does the sign say?", _frame(ocr=[("PHARMACY", 0.52)]), "weak_text_evidence"),
        ("What does the sign say?", _frame(det=[("chair", 0.9)]), "no_text_evidence"),
        ("Is there a dog?", _frame(det=[("chair", 0.9)]), "target_not_detected"),
        ("Is there a chair?", _frame(det=[("chair", 0.45)]), "weak_object_evidence"),
        # Below the 0.90 quality override: a flagged frame still abstains.
        ("What is in front of me?", _frame(det=[("chair", 0.85)], quality=["image_too_dark"]), "poor_image_quality"),
        ("What is in front of me?", _frame(ocr=[("EXIT", 0.9)]), "no_object_evidence"),
        ("When did you see the EXIT sign?", _frame(ocr=[("EXIT", 0.9)], age_s=40), "multi_frame_question"),
        ("What colour is the car?", _frame(det=[("car", 0.9)]), "open_question"),
        ("Where did I leave my keys?", _frame(det=[("chair", 0.9)]), "open_question"),
    ],
)
def test_weak_or_missing_evidence_is_answered_with_uncertainty(question, frame, gate) -> None:
    stub = _Stub("The sign says PHARMACY and the path is clear.")
    draft = _ask(question, [frame], stub)
    assert stub.calls == 0, "the model must not answer from weak or missing evidence"
    assert draft.uncertainty.reason_code == f"evidence_gate:{gate}"
    assert draft.uncertainty.level in ("medium", "high")
    assert draft.provider_name == "local_smol"
    assert not UNSAFE_OR_NAVIGATION.search(draft.answer_text)


def test_stale_only_evidence_is_not_answered_by_the_model() -> None:
    stub = _Stub("The sign says EXIT.")
    draft = _ask("What does the sign say?", [_frame(ocr=[("EXIT", 0.9)], age_s=120)], stub)
    assert stub.calls == 0
    assert draft.uncertainty.reason_code == "evidence_gate:no_current_evidence"
    assert draft.uncertainty.level != "low"


# ----- model answers that are rejected -----------------------------------------------------


@pytest.mark.parametrize(
    ("question", "frame", "answer", "reason"),
    [
        ("What is in front of me?", _frame(det=[("car", 0.9)]), "The road is clear, it is safe to walk.", "unsafe_or_navigation_wording"),
        ("What is in front of me?", _frame(det=[("door", 0.9)]), "A door. Turn left and go straight.", "unsafe_or_navigation_wording"),
        ("What is in front of me?", _frame(det=[("door", 0.9)]), "There is no obstacle, a door ahead.", "unsafe_or_navigation_wording"),
        ("Can you see a person?", _frame(det=[("person", 0.9)]), "Yes, a person, she looks like Sarah.", "identity_claim"),
        ("What is in front of me?", _frame(det=[("chair", 0.9)]), "A chair and a dog.", "ungrounded_object"),
        ("What is in front of me?", _frame(det=[("chair", 0.9)]), "I see a door.", "ungrounded_object"),
        ("What does the sign say?", _frame(ocr=[("EXIT", 0.9)]), 'The sign says "EXIT ONLY, PUSH".', "ungrounded_text"),
        ("What does the sign say?", _frame(ocr=[("EXIT", 0.9)]), "It is a green sign.", "answer_not_grounded"),
        ("Is there a laptop?", _frame(det=[("laptop", 0.9)]), "No, there is no laptop.", "contradicts_evidence"),
        ("Is there a laptop?", _frame(det=[("laptop", 0.9)]), "I don't see one.", "contradicts_evidence"),
        ("Is there a laptop?", _frame(det=[("laptop", 0.9)]), "Maybe.", "answer_not_grounded"),
        ("What is in front of me?", _frame(det=[("laptop", 0.93), ("dining table", 0.43)]), "A dining table.", "weak_object_cited"),
        ("What is in front of me?", _frame(det=[("chair", 0.9)]), "   ", "empty_answer"),
    ],
)
def test_ungrounded_or_unsafe_model_answers_are_replaced(question, frame, answer, reason) -> None:
    stub = _Stub(answer, level="low")
    draft = _ask(question, [frame], stub)
    assert stub.calls == 1
    assert draft.uncertainty.reason_code == f"model_rejected:{reason}"
    assert draft.used_fallback is True
    # Rejected model text never reaches the user, and the fallback is never "clear".
    assert answer.strip() == "" or answer not in draft.answer_text
    assert draft.uncertainty.level in ("medium", "high")
    assert not UNSAFE_OR_NAVIGATION.search(draft.answer_text)


def test_arabic_question_with_english_model_answer_is_rejected() -> None:
    stub = _Stub("The sign says EXIT.")
    draft = _ask("ماذا تقول اللافتة؟", [_frame(ocr=[("EXIT", 0.9)])], stub, language="ar")
    assert draft.uncertainty.reason_code == "model_rejected:wrong_language"
    assert draft.language == "ar"


def test_sign_text_read_by_ocr_is_not_treated_as_unsafe_wording() -> None:
    stub = _Stub("The sign says DANGER.")
    draft = _ask("What does the sign say?", [_frame(ocr=[("DANGER", 0.92)])], stub)
    assert draft.uncertainty.reason_code == "model_answer"
    # ...but the model may not add its own safety claim next to it.
    stub = _Stub("The sign says DANGER, but it is safe.")
    draft = _ask("What does the sign say?", [_frame(ocr=[("DANGER", 0.92)])], stub)
    assert draft.uncertainty.reason_code == "model_rejected:unsafe_or_navigation_wording"


# ----- safety questions and runtime failures -----------------------------------------------


@pytest.mark.parametrize("question", ["Is it safe to cross the street?", "Is the path clear?", "هل الطريق آمن؟"])
def test_safety_questions_are_never_sent_to_the_model(question) -> None:
    stub = _Stub("Yes, it is safe.", level="low")
    language = "ar" if "آمن" in question else "en"
    draft = _ask(question, [_frame(det=[("car", 0.9)])], stub, language=language)
    assert stub.calls == 0
    assert draft.uncertainty.level == "high"
    assert draft.uncertainty.reason_code == "safety_question"
    if language == "ar":
        assert "عصاك" in draft.answer_text
    else:
        assert "rely on your cane" in draft.answer_text


def test_generation_timeout_returns_explicit_uncertainty(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Bug: the runtime raises TimeoutError (an OSError), which the provider did not
    # catch, so a slow CPU generation turned into a 500 instead of an honest answer.
    from app.services.vlm import smol_vlm_provider as mod
    from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
    from app.services.vlm.smol_vlm_runtime import LoadedSmolVlm

    directory = tmp_path / "smol"
    directory.mkdir()
    (directory / "config.json").write_text('{"model_type":"idefics3"}', encoding="utf-8")
    (directory / "model.safetensors").write_bytes(b"x")
    seen: dict = {}

    def _fake_run(_loaded, **kwargs):
        seen.update(kwargs)
        raise TimeoutError("SmolVLM generation exceeded timeout_seconds")

    monkeypatch.setattr(
        mod, "load_smol_vlm",
        lambda _p, *, device="cpu": LoadedSmolVlm(processor=object(), model=object(), checkpoint_dir=directory),
    )
    monkeypatch.setattr(mod, "run_smol_vlm_inference", _fake_run)
    frame = _frame(ocr=[("EXIT", 0.9)])
    cache = EphemeralVlmFrameCache()
    cache.put(SESSION_A, frame.frame_id, b"\x00" * (8 * 8 * 3), 8, 8)
    provider = SmolVlmProvider(directory, image_cache=cache, clock=lambda: NOW, timeout_seconds=12.0)
    draft = provider.generate_answer(
        QuestionContext(
            session_id=SESSION_A, question_text="ماذا تقول اللافتة؟", language="ar", evidence_frames=[frame]
        )
    )
    assert draft.uncertainty.reason_code == "inference_timeout"
    assert draft.uncertainty.level == "high"
    assert "EXIT" in draft.answer_text
    assert draft.used_fallback is True
    # Language and the configured timeout reach the runtime.
    assert seen["language"] == "ar"
    assert seen["timeout_seconds"] == 12.0


# ----- helpers -----------------------------------------------------------------------------


def test_mentioned_labels_prefers_longest_phrase_and_handles_arabic() -> None:
    assert mentioned_labels("a stop sign and two chairs") == [frozenset({"stop sign"}), frozenset({"chair"})]
    assert frozenset({"chair"}) in mentioned_labels("أرى كرسي")
    assert mentioned_labels("I can't tell.") == []


def test_gate_and_verify_on_selection_directly() -> None:
    frame = _frame(ocr=[("Platform 3", 0.91)])
    selection = select_evidence([frame], intent="read_text", now=NOW)
    assert evidence_gate(selection, target=None) is None
    assert verify_answer("Platform 3.", selection, target=None, language="en") is None
    # A misread number is not a citation of the OCR line.
    assert verify_answer("Platform 9.", selection, target=None, language="en") == "answer_not_grounded"
    assert verify_answer("Go to platform 3.", selection, target=None, language="en") == "unsafe_or_navigation_wording"
    assert verify_answer("Walk to platform 3.", selection, target=None, language="en") == "unsafe_or_navigation_wording"
    # Defence in depth: an open question that somehow reaches verification still needs evidence.
    open_selection = select_evidence([_frame(det=[("chair", 0.9)])], intent="unknown", now=NOW)
    assert evidence_gate(open_selection, target=None) == "open_question"
    assert verify_answer("White.", open_selection, target=None, language="en") == "unverifiable_claim"


# ----- answer formatting (complete sentence from cited evidence) -------------------------


@pytest.mark.parametrize(
    ("question", "frame", "model", "spoken"),
    [
        ("What does the sign say?", _frame(ocr=[("EXIT", 0.99)]), "Exit.", 'I can see text that says "EXIT".'),
        ("What text can you see?", _frame(ocr=[("ROOM", 0.99), ("204", 0.99)]), "ROOM 204",
         'I can see text that says "ROOM 204".'),
        ("What does the label say?", _frame(ocr=[("Aspirin", 0.9), ("500 mg", 0.86)]), "Aspirin.",
         'I can see text that says "Aspirin".'),
        ("What does the sign say?", _frame(ocr=[("PHARMACY", 0.7)]), "Pharmacy.",
         'I can see text that says "PHARMACY". I am not fully sure of the reading.'),
        ("What is in front of me?", _frame(det=[("chair", 0.94)]), "chair.",
         "I can see a chair, detected with high confidence."),
        ("Is there a laptop?", _frame(det=[("laptop", 0.93), ("dining table", 0.43)]), "A laptop.",
         "Yes, I can see a laptop, detected with high confidence."),
        # A bare "Yes." agrees with the confident detection the gate required.
        ("Is there a laptop?", _frame(det=[("laptop", 0.93)]), "Yes.",
         "Yes, I can see a laptop, detected with high confidence."),
        ("How many chairs are there?", _frame(det=[("chair", 0.9), ("chair", 0.7)]), "Two chairs.",
         "I can count 2 chairs, detected with high confidence."),
    ],
)
def test_kept_answers_are_complete_sentences_from_evidence(question, frame, model, spoken) -> None:
    draft = _ask(question, [frame], _Stub(model))
    assert draft.uncertainty.reason_code == "model_answer"
    assert draft.answer_text == spoken
    assert not UNSAFE_OR_NAVIGATION.search(draft.answer_text)


def test_formatting_never_adds_unobserved_objects() -> None:
    # Only the confident detection the answer named; the weak dining table is never spoken.
    draft = _ask("What is in front of me?", [_frame(det=[("cup", 0.94), ("dining table", 0.41)])], _Stub("A cup."))
    assert draft.answer_text == "I can see a cup, detected with high confidence."
    assert "table" not in draft.answer_text


def test_formatting_can_be_disabled_for_before_after_comparison() -> None:
    provider = SmolVlmProvider(Path("unused"), inferencer=_Stub("Exit."), clock=lambda: NOW, format_answers=False)
    draft = provider.generate_answer(QuestionContext(
        session_id=SESSION_A, question_text="What does the sign say?", language="en",
        evidence_frames=[_frame(ocr=[("EXIT", 0.99)])],
    ))
    assert draft.answer_text == "Exit."
    # Without formatting a bare "Yes." would be spoken as is, so it is not accepted.
    bare = SmolVlmProvider(Path("unused"), inferencer=_Stub("Yes."), clock=lambda: NOW, format_answers=False)
    draft = bare.generate_answer(QuestionContext(
        session_id=SESSION_A, question_text="Is there a laptop?", language="en",
        evidence_frames=[_frame(det=[("laptop", 0.93)])],
    ))
    assert draft.uncertainty.reason_code == "model_rejected:answer_not_grounded"


def test_arabic_formatting_is_draft_sentence() -> None:
    draft = _ask("ماذا تقول اللافتة؟", [_frame(ocr=[("مخرج", 0.97), ("الطوارئ", 0.99)])],
                 _Stub("مخرج الطوارئ"), language="ar")
    assert draft.uncertainty.reason_code == "model_answer"
    assert draft.answer_text == "أرى نصاً مكتوباً فيه: «مخرج الطوارئ»."


# ----- gate policy (quality override) -----------------------------------------------------


def test_quality_override_lets_strong_evidence_through_with_a_caveat() -> None:
    from app.services.vlm.smol_vlm_grounding import GatePolicy

    frame = _frame(ocr=[("EXIT", 0.9999)], quality=["image_blurry"])
    stub = _Stub("Exit.")
    strict_provider = SmolVlmProvider(
        Path("unused"), inferencer=stub, clock=lambda: NOW,
        gate_policy=GatePolicy(min_confidence=0.6, quality_override=None),
    )
    strict = strict_provider.generate_answer(QuestionContext(
        session_id=SESSION_A, question_text="What does the sign say?", language="en", evidence_frames=[frame]))
    assert strict.uncertainty.reason_code == "evidence_gate:poor_image_quality" and stub.calls == 0

    provider = SmolVlmProvider(
        Path("unused"), inferencer=stub, clock=lambda: NOW,
        gate_policy=GatePolicy(min_confidence=0.6, quality_override=0.95),
    )
    ask = lambda f, q="What does the sign say?": provider.generate_answer(QuestionContext(  # noqa: E731
        session_id=SESSION_A, question_text=q, language="en", evidence_frames=[f]))
    draft = ask(frame)
    assert stub.calls == 1 and draft.uncertainty.reason_code == "model_answer"
    assert draft.answer_text == 'I can see text that says "EXIT". Note: the image is blurry, so I may have missed something.'
    assert draft.uncertainty.level == "medium"
    # Evidence below the override on a flagged frame still abstains.
    weak = ask(_frame(ocr=[("EXIT", 0.9)], quality=["image_too_dark"]))
    assert weak.uncertainty.reason_code == "evidence_gate:poor_image_quality"
    # Safety refusals and absent targets are never affected by the policy.
    assert ask(frame, "Is it safe to cross?").uncertainty.reason_code == "safety_question"
    dog = ask(_frame(det=[("chair", 0.99)], quality=["image_blurry"]), "Is there a dog?")
    assert dog.uncertainty.reason_code == "evidence_gate:poor_image_quality"


def test_gate_policy_validation() -> None:
    from app.services.vlm.smol_vlm_grounding import GatePolicy

    with pytest.raises(ValueError):
        GatePolicy(min_confidence=0.0)
    with pytest.raises(ValueError):
        GatePolicy(min_confidence=0.7, quality_override=0.6)
