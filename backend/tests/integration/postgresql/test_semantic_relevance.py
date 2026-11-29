"""Real pgvector parity; owned sessions and synthetic vectors only."""
from datetime import timedelta

import pytest

from app.schemas.evidence import AnalysisRun, ObjectDetection
from app.services.memory.semantic_search import BACKGROUND_PROMPTS, search
from tests.integration.postgresql.test_private_image_storage import images_world  # noqa: F401

pytestmark = pytest.mark.postgresql


class Embedder:
    name, model_version = "fixture", "test"

    def embed_text(self, text):
        return ([0., 1.] if text in BACKGROUND_PROMPTS else [1., 0.]) + [0.] * 510


def test_hybrid_pgvector_quality_session_expiration_and_label_only(images_world):
    w = images_world
    good, dark, label_only = w.seed(), w.seed(), w.seed()
    for frame in (good, dark, label_only):
        frame.detections = [ObjectDetection(label="cup", confidence=.9, bbox=frame.detections[0].bbox)]
        frame.provenance.quality_issues = []
        frame.provenance.detection = AnalysisRun(provider="fixture", status="ok")
    dark.provenance.quality_issues = ["image_too_dark", "image_blurry"]
    label_only.clip_embedding = None
    for frame in (good, dark, label_only):
        assert w.memory.refresh(frame, retention=timedelta(seconds=180), now=w.clock())
    args = dict(now=w.clock(), retention=timedelta(seconds=180), limit=12)
    hits = search(w.memory, Embedder(), w.session.session_id, "Something used for drinking", **args)
    assert {h.evidence.frame_id for h in hits} == {good.frame_id, label_only.frame_id}
    assert search(w.memory, Embedder(), w.other.session_id, "cup", **args) == []
    w.clock.advance(180)
    args["now"] = w.clock()
    assert search(w.memory, Embedder(), w.session.session_id, "cup", **args) == []
