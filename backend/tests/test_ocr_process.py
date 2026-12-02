from types import SimpleNamespace
import time

import pytest

from app.services.vision.adapters import PaddleOcrEngine
from app.services.vision.ocr_process import ProcessOcrEngine
from app.services.vision.pipeline import StepTimeout
from app.services.vision.preprocessing import DecodedImage


class FakeEngine:
    def __init__(self, **kwargs):
        pass

    def warmup(self, image):
        return {"en": 1.0, "ar": 2.0}

    def read(self, image, languages):
        if image.rgb[0] == 1:
            time.sleep(.4)
        return [image.rgb[0]]


def image(value=1):
    return DecodedImage(640, 480, bytes([value]) * (640 * 480 * 3))


def test_ocr_child_deadline_has_no_stale_reply_or_queued_frames(caplog):
    engine = ProcessOcrEngine(factory=FakeEngine)
    try:
        with caplog.at_level("INFO"):
            engine.warmup(image())
        assert "language=en" in caplog.text and "language=ar" in caplog.text
        started = time.monotonic()
        with pytest.raises(StepTimeout):
            engine.read_with_timeout(image(), {"en"}, timeout=.05)
        assert time.monotonic() - started < .35
        with pytest.raises(StepTimeout):
            engine.read_with_timeout(image(2), {"en"}, timeout=.05)
        # Wait for the deliberately slow OLD capture to finish. Its answer must
        # be discarded rather than being attributed to this new capture.
        assert engine._connection.poll(3)
        assert engine.read_with_timeout(image(9), {"en"}, timeout=2) == [9]
    finally:
        child = engine._process
        engine.close()
        assert not child.is_alive()


def test_explicit_read_waits_for_a_busy_child_and_reads_its_own_frame():
    """Read text must not fail just because a background frame still owns the child."""
    engine = ProcessOcrEngine(factory=FakeEngine)
    try:
        engine.warmup(image())
        with pytest.raises(StepTimeout):
            engine.read_with_timeout(image(), {"en"}, timeout=.05)  # slow frame keeps running
        # A background frame gives up at once...
        with pytest.raises(StepTimeout):
            engine.read_with_timeout(image(2), {"en"}, timeout=.05)
        # ...an explicit Read text waits for it, discards it, and reads its own pixels.
        assert engine.read_with_timeout(image(7), {"en"}, timeout=3, wait_pending=True) == [7]
    finally:
        engine.close()


def test_close_terminates_a_busy_ocr_child():
    engine = ProcessOcrEngine(factory=FakeEngine)
    engine.warmup(image())
    with pytest.raises(StepTimeout):
        engine.read_with_timeout(image(), {"en"}, timeout=.01)
    child = engine._process
    engine.close()
    assert not child.is_alive()


def test_arabic_recognizer_warms_even_when_primary_finds_no_text(monkeypatch):
    np = pytest.importorskip("numpy")
    calls = []
    engine = object.__new__(PaddleOcrEngine)
    engine._v3 = True
    engine._language = "en"
    engine._secondary_language = "ar"
    engine._det_kwargs = {}
    engine._engine = SimpleNamespace(predict=lambda pixels: calls.append("en") or [])
    engine._secondary = SimpleNamespace(predict=lambda pixels, **kwargs: calls.append("ar") or [])
    monkeypatch.setattr("app.services.vision.adapters._to_array", lambda decoded: np.zeros((480, 640, 3), dtype=np.uint8))
    timings = engine.warmup(image())
    assert calls == ["en", "ar"]
    assert set(timings) == {"en", "ar"}


def test_demo_defaults_let_real_ocr_finish():
    """Real OCR on a sign takes ~5-8 s on the demo laptop (EN+AR, CPU).

    Earlier limits (2.5 s per frame, ~3 s left for Read text) discarded every
    result, so Read text always answered "couldn't read". OCR runs in-process
    by default (the child process is opt-in).
    """
    from app.config import Settings
    from app.services.vision.ingestion import READ_TEXT_BUDGET_SECONDS, READ_TEXT_REUSE_WAIT_SECONDS
    settings = Settings(_env_file=None)
    assert settings.vision_ocr_process_enabled is False
    assert settings.vision_ocr_frame_timeout_seconds >= 10
    # Read text reuses background OCR already running on a frame from the tap,
    # else reads the newest frame with enough budget left for one real run.
    assert READ_TEXT_REUSE_WAIT_SECONDS <= 6
    assert READ_TEXT_BUDGET_SECONDS - READ_TEXT_REUSE_WAIT_SECONDS >= 8
    assert READ_TEXT_BUDGET_SECONDS < 17  # the installed app waits 17 s


def test_ocr_detector_input_is_capped_but_recognition_stays_full_size(monkeypatch):
    """720x960 frames made text detection ~2.8 s; capping only the detector
    input at 640 (the old 480x640 size) brings it to ~1.5 s on the demo laptop."""
    np = pytest.importorskip("numpy")
    from app.config import Settings
    assert Settings(_env_file=None).vision_ocr_det_max_side == 640
    seen = []
    engine = object.__new__(PaddleOcrEngine)
    engine._v3 = True
    engine._language = "en"
    engine._secondary = None
    engine.languages = frozenset({"en"})
    engine._det_kwargs = {"text_det_limit_type": "max", "text_det_limit_side_len": 640}
    def predict(pixels, **kwargs):
        seen.append((pixels.shape, kwargs))
        return []
    engine._engine = SimpleNamespace(predict=predict)
    monkeypatch.setattr("app.services.vision.adapters._to_array",
                        lambda decoded: np.zeros((decoded.height, decoded.width, 3), dtype=np.uint8))
    engine.read(DecodedImage(720, 960, bytes(720 * 960 * 3)), frozenset({"en"}))
    shape, kwargs = seen[0]
    assert shape[:2] == (960, 720)  # full-resolution pixels for sharp recognition crops
    assert kwargs == {"text_det_limit_type": "max", "text_det_limit_side_len": 640}


def test_read_text_waits_for_a_busy_worker_slot_instead_of_failing_at_once():
    """Phone log: Read text answered "busy" in 59 ms because timed-out background
    jobs still held every executor slot. Background work is still refused."""
    from app.services.vision.pipeline import InferenceExecutor
    executor = InferenceExecutor(max_workers=1)
    try:
        with pytest.raises(StepTimeout):
            executor.run(time.sleep, 0.4, timeout=0.01)  # runaway job keeps the only slot
        with pytest.raises(StepTimeout):
            executor.run(lambda: "background", timeout=1.0)  # refused at once
        started = time.monotonic()
        assert executor.run(lambda: "read text", timeout=3.0, wait_for_slot=True) == "read text"
        assert time.monotonic() - started < 2.0
    finally:
        executor.shutdown()


def test_read_text_has_priority_over_background_frames_in_child_mode():
    """Child mode: a background frame waiting for its reply must not keep Read
    text waiting for the lock, and no new background frame is sent meanwhile."""
    import threading
    engine = ProcessOcrEngine(factory=FakeEngine, frame_timeout=5)
    try:
        engine.warmup(image())
        background = {}
        def run_background():
            try:
                background["result"] = engine.read(image(), {"en"})  # slow (0.4 s) frame
            except StepTimeout:
                background["result"] = "yielded"
        worker = threading.Thread(target=run_background)
        worker.start()
        time.sleep(0.1)  # background frame now owns the child
        started = time.monotonic()
        assert engine.read_with_timeout(image(7), {"en"}, timeout=5, wait_pending=True) == [7]
        assert time.monotonic() - started < 2.0
        worker.join(2)
        assert background["result"] == "yielded"
        # While Read text is pending, background frames are skipped at once.
        engine._priority = 1
        with pytest.raises(StepTimeout):
            engine.read(image(3), {"en"})
        engine._priority = 0
        assert engine.read(image(4), {"en"}) == [4]
    finally:
        engine.close()
