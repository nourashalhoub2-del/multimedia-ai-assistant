"""OpenCLIP zero-shot scoring for a possible closed door.

The image embedding is produced by the normal vision pipeline. Text prompts
are encoded locally by that same OpenCLIP provider and cached in memory.
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass

from app.services.vision.embeddings.similarity import cosine_distance
from app.schemas.evidence import BoundingBox

CLOSED_DOOR_PROMPTS = (
    "a photo of a closed door",
    "a closed interior door directly ahead",
)
COMPETING_PROMPTS = (
    "an open door",
    "a doorway",
    "a photo of a wall",
    "a hallway",
)


@dataclass(frozen=True)
class DoorPromptScore:
    probability: float
    margin: float
    closed_similarity: float
    competing_similarity: float


@dataclass(frozen=True)
class DoorAssessment:
    state: str  # closed | open | unsure
    uncertain: bool = False
    margin: float | None = None


def detector_door_state(label: str) -> DoorAssessment:
    return DoorAssessment({"closed door": "closed", "open door": "open"}.get(label, "unsure"))


class DoorPromptScorer:
    """Scores an existing image vector against fixed, local text prompts."""

    def __init__(self, text_encoder: object, *, temperature: float = 100.0) -> None:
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

    def classify_crop(self, preview: tuple[bytes, int, int], bbox: BoundingBox, label: str) -> DoorAssessment:
        """Encode only the detected door rectangle; never persist the crop."""
        from PIL import Image

        rgb, width, height = preview
        image = Image.frombytes("RGB", (width, height), rgb)
        left, top = int(bbox.x_min * width), int(bbox.y_min * height)
        right = min(width, max(left + 1, math.ceil(bbox.x_max * width)))
        bottom = min(height, max(top + 1, math.ceil(bbox.y_max * height)))
        crop = image.crop((left, top, right, bottom))
        embed = getattr(self._encoder, "embed_rgb", None)
        if not callable(embed):
            return detector_door_state(label)
        vector = embed(crop.tobytes(), crop.width, crop.height)
        similarities = [1.0 - cosine_distance(vector, prompt) for prompt in self._prompt_vectors()]
        closed, opened, other = max(similarities[:2]), max(similarities[2:4]), max(similarities[4:])
        margin = closed - opened
        if max(closed, opened) <= other + 0.01 or abs(margin) <= 0.01:
            return DoorAssessment("unsure", True, margin)
        state = "closed" if margin > 0 else "open"
        detector = detector_door_state(label).state
        if detector != "unsure" and detector != state:
            return DoorAssessment("unsure", True, margin)
        return DoorAssessment(state, abs(margin) < 0.04, margin)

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
