"""Local OpenCLIP prompt comparisons for ephemeral detected-door crops.

Text vectors are cached in memory. The legacy vector-score API remains available;
the active state classifier only uses the crop and never detector state wording.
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

STATE_CLOSED_PROMPTS = ("a photo of a closed door", "a shut interior door", "a door fully closed in its frame")
STATE_OPEN_PROMPTS = ("a photo of an open doorway showing the next room", "an open door with a visible opening",
                      "a doorway opening into another room")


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
    # Detector wording identifies candidate boxes, never the door state.
    return DoorAssessment("unsure")


class DoorPromptScorer:
    """Scores an existing image vector against fixed, local text prompts."""

    def __init__(self, text_encoder: object, *, temperature: float = 100.0, min_margin: float = 0.08,
                 calibration_dir: str | None = None) -> None:
        if temperature <= 0:
            raise ValueError("temperature must be positive")
        self._encoder = text_encoder
        self._temperature = temperature
        self._lock = threading.Lock()
        self._vectors: list[list[float]] | None = None
        self._state_vectors = None
        self._min_margin = min_margin
        self._calibration_dir = calibration_dir
        self._prototypes = None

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
        with self._lock:
            if self._state_vectors is None:
                self._state_vectors = [self._encoder.embed_text(p) for p in (*STATE_CLOSED_PROMPTS, *STATE_OPEN_PROMPTS)]
            if self._calibration_dir and self._prototypes is None:
                from app.services.alerts.door_calibration import load_prototypes
                self._prototypes = load_prototypes(self._encoder, self._calibration_dir)
        if self._prototypes is not None:
            closed, opened = [1.0 - cosine_distance(vector, p) for p in self._prototypes]
        else:
            scores = [1.0 - cosine_distance(vector, prompt) for prompt in self._state_vectors]
            closed, opened = sum(scores[:3]) / 3, sum(scores[3:]) / 3
        margin = closed - opened
        if abs(margin) < self._min_margin or abs(margin) < 1e-9:
            return DoorAssessment("unsure", False, margin)
        state = "closed" if margin > 0 else "open"
        return DoorAssessment(state, False, margin)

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


def same_box_position(left: tuple, right: tuple) -> bool:
    intersection = max(0., min(left[2], right[2])-max(left[0], right[0])) * max(0., min(left[3], right[3])-max(left[1], right[1]))
    areas = [(b[2]-b[0])*(b[3]-b[1]) for b in (left, right)]
    union = sum(areas) - intersection
    return union > 0 and intersection / union >= .8
