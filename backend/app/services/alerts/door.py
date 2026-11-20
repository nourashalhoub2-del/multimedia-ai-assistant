"""OpenCLIP zero-shot scoring for a possible closed door.

The image embedding is produced by the normal vision pipeline. Text prompts
are encoded locally by that same OpenCLIP provider and cached in memory.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass

from app.services.vision.embeddings.similarity import cosine_distance

CLOSED_DOOR_PROMPTS = (
    "a photo of a closed door",
    "a closed interior door directly ahead",
)
COMPETING_PROMPTS = (
    "an open door",
    "a doorway",
    "a photo of an indoor scene",
    "a photo of an outdoor scene",
    "a photo of a wall",
)


@dataclass(frozen=True)
class DoorPromptScore:
    probability: float
    margin: float
    closed_similarity: float
    competing_similarity: float


class DoorPromptScorer:
    """Scores an existing image vector against fixed, local text prompts."""

    def __init__(self, text_encoder: object, *, temperature: float = 20.0) -> None:
        if temperature <= 0:
            raise ValueError("temperature must be positive")
        self._encoder = text_encoder
        self._temperature = temperature
        self._lock = threading.Lock()
        self._vectors: list[list[float]] | None = None

    def score(self, image_vector: list[float]) -> DoorPromptScore:
        vectors = self._prompt_vectors()
        similarities = [1.0 - cosine_distance(image_vector, vector) for vector in vectors]
        closed = max(similarities[: len(CLOSED_DOOR_PROMPTS)])
        competing = max(similarities[len(CLOSED_DOOR_PROMPTS) :])
        logits = [value * self._temperature for value in similarities]
        peak = max(logits)
        weights = [math.exp(value - peak) for value in logits]
        closed_probability = sum(weights[: len(CLOSED_DOOR_PROMPTS)]) / sum(weights)
        return DoorPromptScore(
            probability=round(closed_probability, 4),
            margin=round(closed - competing, 4),
            closed_similarity=round(closed, 4),
            competing_similarity=round(competing, 4),
        )

    def _prompt_vectors(self) -> list[list[float]]:
        with self._lock:
            if self._vectors is None:
                embed_text = getattr(self._encoder, "embed_text", None)
                if not callable(embed_text):
                    raise RuntimeError("embedding provider does not support text prompts")
                self._vectors = [
                    embed_text(prompt)
                    for prompt in (*CLOSED_DOOR_PROMPTS, *COMPETING_PROMPTS)
                ]
            return self._vectors
