"""Task 45 — heavy local inference never runs concurrently (fake models, no weights).

Each fake model records how many fake-model calls are in flight at once,
independently of the gate's own counters. The gate must keep that at 1 across
vision steps, SmolVLM and Whisper, even when many threads submit work at once.
"""

from __future__ import annotations

import io
import threading
import time
import wave
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from PIL import Image

from app.schemas.sessions import ConsentRecord
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.inference_gate import GATE, InferenceGate, heavy_inference
from app.services.speech.audio import validate_wav
from app.services.speech.providers import FasterWhisperStt
from app.services.vision.decoder import PillowDecoder
from app.services.vision.pipeline import InferenceExecutor, VisionPipeline
from app.services.vision.providers import RawDetection, RawOcrLine
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.fixtures.evidence import SESSION_A, sample_evidence

_WORK_SECONDS = 0.02


class Overlap:
    """Counts concurrent fake-model calls (ground truth, independent of the gate)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.active = 0
        self.max_active = 0
        self.calls: list[str] = []

    def run(self, name: str) -> None:
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            self.calls.append(name)
        time.sleep(_WORK_SECONDS)
        with self._lock:
            self.active -= 1


class SlowDetector:
    name, model_version, labels = "slow-det", "t", frozenset({"chair"})

    def __init__(self, overlap: Overlap) -> None:
        self.overlap = overlap

    def detect(self, image):
        self.overlap.run("detection")
        return [RawDetection("chair", 0.9, (0.1, 0.1, 0.5, 0.5), normalized=True)]


class SlowOcr:
    name, model_version, languages = "slow-ocr", "t", frozenset({"en"})

    def __init__(self, overlap: Overlap) -> None:
        self.overlap = overlap

    def read(self, image, languages):
        self.overlap.run("ocr")
        return [RawOcrLine("EXIT", 0.9, (0.1, 0.1, 0.3, 0.2), normalized=True, language="en")]


class SlowEmbedder:
    name, model_version, dimensions = "slow-emb", "t", 4

    def __init__(self, overlap: Overlap) -> None:
        self.overlap = overlap

    def embed_rgb(self, rgb, width, height):
        self.overlap.run("embedding")
        return [0.5, 0.5, 0.5, 0.5]


def _png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (120, 130, 140)).save(buf, "PNG")
    return buf.getvalue()


def _wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 8000)
    return buf.getvalue()


def _pipeline(overlap: Overlap, *, timeout: float | None) -> VisionPipeline:
    return VisionPipeline(
        detector=SlowDetector(overlap),
        ocr=SlowOcr(overlap),
        embedder=SlowEmbedder(overlap),
        embedding_dimensions=4,
        decoder=PillowDecoder(),
        step_timeout_seconds=timeout,
        # Six concurrent test frames need six bounded admission slots. The
        # executor now rejects excess work rather than queuing it unboundedly.
        executor=InferenceExecutor(max_workers=6) if timeout else None,
    )


def _process(pipeline: VisionPipeline) -> None:
    now = datetime.now(timezone.utc)
    result = pipeline.process_frame(
        session_id=uuid4(),
        consent=ConsentRecord(policy_version="t", camera=True, recorded_at=now),
        session_active=True,
        captured_at=now,
        image_bytes=_png(),
        declared_mime="image/png",
    )
    assert result.status == "complete", result.issues


def _run_threads(targets) -> None:
    errors: list[BaseException] = []

    def wrap(fn):
        def inner():
            try:
                fn()
            except BaseException as exc:  # noqa: BLE001 - surfaced below
                errors.append(exc)
        return inner

    threads = [threading.Thread(target=wrap(t)) for t in targets]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors, errors


@pytest.mark.parametrize("timeout", [None, 10.0], ids=["inline", "executor"])
def test_concurrent_frames_never_overlap_heavy_steps(timeout) -> None:
    overlap = Overlap()
    pipeline = _pipeline(overlap, timeout=timeout)
    try:
        _run_threads([lambda: _process(pipeline)] * 6)
    finally:
        if pipeline.executor:
            pipeline.executor.shutdown()
    assert len(overlap.calls) == 18  # 6 frames x (detection, ocr, embedding)
    assert overlap.max_active == 1


def test_vision_vlm_and_stt_are_serialised_together(tmp_path: Path) -> None:
    overlap = Overlap()
    pipeline = _pipeline(overlap, timeout=None)

    marker = tmp_path / "model.safetensors"
    marker.write_bytes(b"x")

    def fake_vlm(_ctx, selection, **kwargs):
        overlap.run("vlm")
        return ("The sign says EXIT.", [selection.frames[0].frame_id], "medium")

    vlm = SmolVlmProvider(marker, inferencer=fake_vlm)
    frame = EvidenceFrame.from_frame_evidence(
        sample_evidence(captured_at=datetime.now(timezone.utc))
    )
    context = QuestionContext(
        session_id=SESSION_A, question_text="What does the sign say?", language="en",
        evidence_frames=[frame],
    )

    class FakeWhisper:
        def transcribe(self, samples, language, **options):
            assert options["condition_on_previous_text"] is False
            assert options["vad_filter"] is True
            overlap.run("stt")
            return [], type("Info", (), {"language": language})()

    model_dir = tmp_path / "whisper"
    model_dir.mkdir()
    stt = FasterWhisperStt(str(model_dir), model_factory=lambda *a: FakeWhisper(), max_concurrent=4)
    audio = validate_wav(_wav())

    _run_threads(
        [lambda: _process(pipeline)] * 3
        + [lambda: vlm.generate_answer(context)] * 3
        + [lambda: stt.transcribe(audio, "en")] * 3
    )
    # Busy questions may use evidence templates immediately. Once idle, the
    # VLM still runs through the same gate as the other models.
    vlm.generate_answer(context)
    assert {"detection", "ocr", "embedding", "vlm", "stt"} <= set(overlap.calls)
    assert overlap.max_active == 1


def test_queued_step_waiting_on_the_gate_counts_towards_its_timeout() -> None:
    """A frame stuck behind a long inference fails its step with 'timeout' rather
    than running concurrently with it."""
    overlap = Overlap()
    pipeline = _pipeline(overlap, timeout=0.2)
    release = threading.Event()
    holding = threading.Event()

    def hog():
        with heavy_inference("test_hog"):
            holding.set()
            release.wait(5)

    hog_thread = threading.Thread(target=hog)
    hog_thread.start()
    try:
        assert holding.wait(5)
        now = datetime.now(timezone.utc)
        result = pipeline.process_frame(
            session_id=uuid4(),
            consent=ConsentRecord(policy_version="t", camera=True, recorded_at=now),
            session_active=True, captured_at=now, image_bytes=_png(), declared_mime="image/png",
        )
        assert result.evidence is None or result.evidence.provenance.detection.issue == "timeout"
        assert "detector_timeout" in result.issues
        assert overlap.calls == [] or overlap.max_active == 1
    finally:
        release.set()
        hog_thread.join(5)
        pipeline.executor.shutdown()


def test_gate_is_reentrant_for_the_same_thread() -> None:
    gate = InferenceGate()
    with gate.hold("outer"):
        with gate.hold("inner"):
            assert gate.stats()["active"] == 1
    stats = gate.stats()
    assert stats["active"] == 0
    assert stats["calls"] == {"outer": 1}


def test_gate_releases_after_exceptions() -> None:
    gate = InferenceGate()
    with pytest.raises(RuntimeError):
        with gate.hold("boom"):
            raise RuntimeError("model crashed")
    done = threading.Event()

    def other():
        with gate.hold("next"):
            done.set()

    t = threading.Thread(target=other)
    t.start()
    t.join(2)
    assert done.is_set()


def test_global_gate_records_vision_stages() -> None:
    GATE.reset_stats()
    _process(_pipeline(Overlap(), timeout=None))
    calls = GATE.stats()["calls"]
    # >= 1: a detached worker from an earlier timed-out test may still finish here.
    assert all(calls.get(stage, 0) >= 1 for stage in ("detection", "ocr", "embedding"))
