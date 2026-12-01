"""Cold/blocked enrichment must not hold the next live detection."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from app.services.inference_gate import heavy_inference
from app.services.vision.pipeline import InferenceExecutor, StepTimeout
from app.services.vision.providers import RawDetection
from app.services.vision.warmup import warmup_pipeline
from tests.test_vision_pipeline import FakeDetector, FakeOcr, _pipeline, _run


def test_next_live_boxes_publish_while_ocr_is_still_running():
    entered, release = Event(), Event()

    class SlowOcr(FakeOcr):
        def read(self, image, languages):
            entered.set()
            assert release.wait(5)
            return []

    pipeline = _pipeline(detector=FakeDetector([RawDetection("door", .8, (0, 0, 32, 24))]), ocr=SlowOcr())
    pipeline.executor = InferenceExecutor(max_workers=1)
    pipeline.live_detection_executor = InferenceExecutor(max_workers=1)
    pipeline.step_timeout_seconds = 2
    pool = ThreadPoolExecutor(max_workers=1)
    retained = pool.submit(_run, pipeline)
    try:
        assert entered.wait(2)
        current = _run(pipeline, preview_only=True)
        assert current.evidence.provenance.detection.status == "ok"
        assert current.evidence.detections[0].label == "door"
        assert current.evidence.provenance.ocr.status == "skipped"
        assert not retained.done(), "live detection waited behind slow OCR"
    finally:
        release.set()
        retained.result(timeout=3)
        pool.shutdown()
        pipeline.executor.shutdown()
        pipeline.live_detection_executor.shutdown()


def test_frame_ocr_deadline_discards_late_text_without_delaying_next_live_boxes():
    entered, release = Event(), Event()

    class SlowOcr(FakeOcr):
        def read(self, image, languages):
            entered.set()
            assert release.wait(5)
            return []

    pipeline = _pipeline(detector=FakeDetector(), ocr=SlowOcr())
    pipeline.executor = InferenceExecutor(max_workers=1)
    pipeline.live_detection_executor = InferenceExecutor(max_workers=1)
    pipeline.step_timeout_seconds = 2
    pipeline.ocr_frame_timeout_seconds = .05
    try:
        result = _run(pipeline)
        assert entered.is_set()
        assert "ocr_timeout" in result.issues
        assert result.evidence.ocr_lines == []
        current = _run(pipeline, preview_only=True)
        assert current.evidence.provenance.detection.status == "ok"
        assert not release.is_set()
    finally:
        release.set()
        pipeline.executor.shutdown()
        pipeline.live_detection_executor.shutdown()


def test_expired_gate_wait_does_not_run_stale_inference():
    called = Event()
    pipeline = _pipeline()
    pipeline.executor = InferenceExecutor(max_workers=1)
    pipeline.step_timeout_seconds = .05
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        with heavy_inference("test_blocker"):
            task = pool.submit(pipeline._invoke, called.set, stage="ocr")
            with pytest.raises(StepTimeout):
                task.result(timeout=2)
        pool.submit(lambda: None).result(timeout=2)
        assert not called.is_set()
    finally:
        pool.shutdown()
        pipeline.executor.shutdown()


def test_warmup_runs_real_provider_calls_before_returning(caplog):
    calls = []
    detector = SimpleNamespace(detect=lambda image: calls.append(("detect", image.width)))
    ocr = SimpleNamespace(languages=frozenset({"en", "ar"}),
                          read=lambda image, langs: calls.append(("ocr", langs)))
    embed = SimpleNamespace(embed_rgb=lambda rgb, w, h: calls.append(("image", len(rgb))),
                            embed_text=lambda text: calls.append(("text", text)))
    pipeline = SimpleNamespace(detector=detector, ocr=ocr, embedder=embed)
    with caplog.at_level("INFO"):
        timings = warmup_pipeline(pipeline)
    assert [c[0] for c in calls] == ["detect", "ocr", "image", "text"]
    assert calls[1][1] == {"en", "ar"}
    assert set(timings) == {"detection", "ocr", "embedding", "embedding_text"}
    assert "vision_warmup_complete" in caplog.text
    assert pipeline._ocr_first_call_pending is False


def test_warmup_failure_cannot_advertise_readiness():
    def fail(image):
        raise RuntimeError("warmup failed")
    pipeline = SimpleNamespace(detector=SimpleNamespace(detect=fail), ocr=None, embedder=None)
    with pytest.raises(RuntimeError, match="warmup failed"):
        warmup_pipeline(pipeline)
