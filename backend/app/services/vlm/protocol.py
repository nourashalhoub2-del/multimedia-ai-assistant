"""VLM provider port."""

from __future__ import annotations

from typing import Protocol

from app.schemas.vlm import QuestionContext, VlmAnswerDraft


class VlmProvider(Protocol):
    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        """Produce a grounded answer draft from question context and evidence."""
        ...
