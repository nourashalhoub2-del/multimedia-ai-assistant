"""Rule-based mock VLM (docs/vlm-adapter-design.md §3)."""

from __future__ import annotations

import re

from app.schemas.evidence import EvidenceRef, Uncertainty, UncertaintyLevel
from app.schemas.vlm import EvidenceFrame, QuestionContext, VlmAnswerDraft

_OCR_INTENT = re.compile(r"\b(sign|read|text|say|written)\b", re.IGNORECASE)
_FRONT_INTENT = re.compile(
    r"\b(in front|what is in front|what's in front|see|visible)\b", re.IGNORECASE
)
_UNSAFE = re.compile(
    r"\b(safe to walk|clear path|safe to proceed|safe to go)\b", re.IGNORECASE
)
# "When did you see X?" / "Where was X?": the user refers to a specific thing, so
# only evidence of that exact thing may answer (never a different sign/object).
_TEMPORAL_INTENT = re.compile(
    r"\b(when|what time|how long ago|last (saw|seen|see))\b", re.IGNORECASE
)
_LOCATION_INTENT = re.compile(r"\bwhere\b", re.IGNORECASE)


def _mentions(question: str, text: str) -> bool:
    """Whole-word, case-insensitive mention of ``text`` in the question (>= 2 chars)."""
    needle = text.strip().lower()
    if len(needle) < 2:
        return False
    return re.search(rf"(?<!\w){re.escape(needle)}(?!\w)", question) is not None


def _clock(frame: EvidenceFrame) -> str:
    return frame.captured_at.strftime("%H:%M") + " UTC"


class MockVlmProvider:
    """Deterministic mock provider for development and tests."""

    provider_name = "mock"

    def __init__(
        self,
        *,
        ocr_confidence_threshold: float = 0.75,
        detection_confidence_threshold: float = 0.60,
    ) -> None:
        self._ocr_threshold = ocr_confidence_threshold
        self._detection_threshold = detection_confidence_threshold

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        frames = context.evidence_frames
        if not frames or not _has_signal(frames):
            return self._empty_evidence_response(context)

        ocr_result = self._try_ocr_answer(context, frames)
        if ocr_result is not None:
            return ocr_result

        detection_result = self._try_detection_answer(context, frames)
        if detection_result is not None:
            return detection_result

        return self._empty_evidence_response(
            context,
            reason_code="no_matching_evidence",
            message="I am not sure. I could not match your question to recent camera evidence.",
        )

    def _empty_evidence_response(
        self,
        context: QuestionContext,
        *,
        reason_code: str = "no_matching_evidence",
        message: str = "I am not sure. I did not see clear text or objects in recent frames.",
    ) -> VlmAnswerDraft:
        return VlmAnswerDraft(
            answer_text=message,
            language=context.language,
            uncertainty=Uncertainty(
                level="high",
                reason_code=reason_code,
                message=message,
            ),
            evidence_refs=[],
            provider_name=self.provider_name,
        )

    def _try_ocr_answer(
        self, context: QuestionContext, frames: list[EvidenceFrame]
    ) -> VlmAnswerDraft | None:
        question = context.question_text.lower()
        ocr_intent = bool(_OCR_INTENT.search(question))
        temporal = bool(_TEMPORAL_INTENT.search(question))
        location = bool(_LOCATION_INTENT.search(question))
        specific = temporal or location

        # Rank: text the question names beats generic reading intent; then, for
        # "when"/"where", the most recent sighting; otherwise the highest score.
        best_key: tuple[int, float] | None = None
        best_frame: EvidenceFrame | None = None
        best_line_text: str | None = None
        best_conf = -1.0

        for frame in frames:
            for line in frame.ocr_lines:
                if not line.text.strip():
                    continue
                named = _mentions(question, line.text)
                if specific and not named:
                    continue
                if not named and not ocr_intent:
                    continue
                score = line.confidence
                if frame.relevance_score is not None:
                    score = (score + frame.relevance_score) / 2
                secondary = frame.captured_at.timestamp() if specific else score
                key = (1 if named else 0, secondary)
                if best_key is None or key > best_key:
                    best_key, best_frame, best_line_text, best_conf = key, frame, line.text, score

        if best_frame is None or best_line_text is None:
            return None

        level: UncertaintyLevel = "low" if best_conf >= self._ocr_threshold else "medium"
        if location:
            # Frames carry time, not place: never imply a location.
            answer = (
                f"I saw a sign saying {best_line_text} at {_clock(best_frame)}, "
                "but I cannot tell where it was."
            )
            return self._finalize(
                context, answer, "medium", best_frame, [best_line_text],
                reason_code="location_unknown",
            )
        if temporal:
            answer = f"I most recently saw a sign saying {best_line_text} at {_clock(best_frame)}."
            return self._finalize(context, answer, level, best_frame, [best_line_text])
        answer = (
            f"The sign appears to say {best_line_text}, based on recent camera evidence."
        )
        return self._finalize(context, answer, level, best_frame, [best_line_text])

    def _try_detection_answer(
        self, context: QuestionContext, frames: list[EvidenceFrame]
    ) -> VlmAnswerDraft | None:
        question = context.question_text.lower()
        front_intent = bool(_FRONT_INTENT.search(question))
        temporal = bool(_TEMPORAL_INTENT.search(question))
        location = bool(_LOCATION_INTENT.search(question))
        specific = temporal or location

        best_key: tuple[int, float] | None = None
        best_frame: EvidenceFrame | None = None
        best_label: str | None = None
        best_conf = -1.0

        for frame in frames:
            for det in frame.detections:
                if not det.label.strip():
                    continue
                named = _mentions(question, det.label)
                if specific and not named:
                    continue
                if not named and not front_intent:
                    continue
                score = det.confidence
                if frame.relevance_score is not None:
                    score = (score + frame.relevance_score) / 2
                secondary = frame.captured_at.timestamp() if specific else score
                key = (1 if named else 0, secondary)
                if best_key is None or key > best_key:
                    best_key, best_frame, best_label, best_conf = key, frame, det.label, score

        if best_frame is None or best_label is None:
            return None

        level: UncertaintyLevel = "low" if best_conf >= self._detection_threshold else "medium"
        if location:
            answer = (
                f"I saw a {best_label} at {_clock(best_frame)}, but I cannot tell where it was."
            )
            return self._finalize(
                context, answer, "medium", best_frame, None, [best_label],
                reason_code="location_unknown",
            )
        if temporal:
            answer = f"I most recently saw a {best_label} at {_clock(best_frame)}."
            return self._finalize(context, answer, level, best_frame, None, [best_label])
        answer = f"I see a {best_label} in recent camera evidence."
        return self._finalize(context, answer, level, best_frame, None, [best_label])

    def _finalize(
        self,
        context: QuestionContext,
        answer_text: str,
        uncertainty_level: UncertaintyLevel,
        frame: EvidenceFrame,
        ocr_snippets: list[str] | None,
        detection_labels: list[str] | None = None,
        *,
        reason_code: str | None = None,
    ) -> VlmAnswerDraft:
        if _UNSAFE.search(answer_text):
            answer_text = "I am not sure based on what the camera recently saw."

        ref = EvidenceRef(
            frame_id=frame.frame_id,
            captured_at=frame.captured_at,
            relevance_score=frame.relevance_score,
            ocr_snippets=ocr_snippets or [line.text for line in frame.ocr_lines[:3]],
            detection_labels=detection_labels
            or [d.label for d in frame.detections[:5]],
        )
        message = (
            "Answer based on recent frames with readable text."
            if uncertainty_level == "low"
            else "Answer based on limited camera evidence."
        )
        return VlmAnswerDraft(
            answer_text=answer_text,
            language=context.language,
            uncertainty=Uncertainty(
                level=uncertainty_level,
                reason_code=reason_code,
                message=message,
            ),
            evidence_refs=[ref],
            provider_name=self.provider_name,
        )


def _has_signal(frames: list[EvidenceFrame]) -> bool:
    for frame in frames:
        if frame.ocr_lines or frame.detections:
            return True
    return False
