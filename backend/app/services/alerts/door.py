"""Local OpenCLIP prompt comparisons for ephemeral detected-door crops.

Text vectors are cached in memory. The legacy vector-score API remains available;
the active state classifier only uses the crop and never detector state wording.
"""

from __future__ import annotations

import math
import logging
import threading
from collections import Counter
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

STATE_CLOSED_PROMPTS = ("a closed door", "a shut wooden door", "a door that is closed")
STATE_OPEN_PROMPTS = ("an open door", "an open doorway showing another room", "a door standing open")
logger = logging.getLogger(__name__)


def visual_door_vote(crop, surroundings) -> tuple[int, float]:
    """Coarse connected contrast region: +1 uniform, -1 opening, 0 ambiguous.

    This is a second vote, never a state claim on its own. Work on tiny RGB grids
    in memory; neither pixels nor derived images are retained or logged.
    """
    def region(image):
        pixels = list(image.resize((24, 24)).getdata())
        bins = [tuple(v // 32 for v in p) for p in pixels]
        dominant = Counter(bins).most_common(1)[0][0]
        base = tuple(v * 32 + 16 for v in dominant)
        different = {i for i, p in enumerate(pixels) if max(abs(a-b) for a, b in zip(p, base)) >= 64}
        largest = 0
        while different:
            seed = different.pop()
            pending, component = [seed], [seed]
            while pending:
                i = pending.pop()
                x, y = i % 24, i // 24
                for nx, ny in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
                    j = ny * 24 + nx
                    if 0 <= nx < 24 and 0 <= ny < 24 and j in different:
                        different.remove(j)
                        pending.append(j)
                        component.append(j)
            if max(i//24 for i in component)-min(i//24 for i in component) >= 10:
                largest = max(largest, len(component))
        uniform = sum(b == dominant for b in bins) / len(bins)
        return largest / len(pixels), uniform

    inside, uniform = region(crop)
    adjacent, _ = region(surroundings)
    opening = max(inside, adjacent)
    if opening >= .20:
        return -1, opening
    if uniform >= .85:
        return 1, opening
    return 0, opening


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

    def __init__(self, text_encoder: object, *, temperature: float = 100.0, min_margin: float = 0.03,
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
        clip_vote = (1 if margin > 0 else -1) if abs(margin) >= max(self._min_margin, 1e-9) else 0
        padding = max(1, (right-left)//4)
        surroundings = image.crop((max(0, left-padding), top, min(width, right+padding), bottom))
        visual_vote, region_fraction = visual_door_vote(crop, surroundings)
        logger.debug("door_votes %.6f %.6f %.6f %d %d %.6f",
            closed, opened, margin, clip_vote, visual_vote, region_fraction)
        state = "unsure"
        if clip_vote == visual_vote and clip_vote != 0:
            state = "closed" if clip_vote > 0 else "open"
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
