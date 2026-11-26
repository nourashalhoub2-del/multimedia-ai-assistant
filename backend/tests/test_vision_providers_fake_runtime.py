"""Provider adapters + VisionRuntime with FAKE runtime modules injected.

The real adapter code (constructor, metadata, preprocessing, colour order,
coordinate mapping, output parsing) and the real runtime lifecycle run here;
only ``onnxruntime`` / ``paddleocr`` are replaced by in-test fakes. This is NOT
real inference: the fake session returns a synthetic tensor.
"""

from __future__ import annotations

import sys
import threading
import types
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")

from app.config import Settings  # noqa: E402
from app.services.vision.factory import VisionRuntime  # noqa: E402
from app.services.vision.preprocessing import DecodedImage  # noqa: E402
from app.services.vision.providers import OcrConfig, ProviderUnavailable, normalize_detections, normalize_ocr  # noqa: E402

SEEN: dict = {}


def fake_onnxruntime(*, fail_load: list[bool] | None = None, names="{0: 'person', 1: 'door'}", output=None):
    mod = types.ModuleType("onnxruntime")

    class SessionOptions:
        intra_op_num_threads = 0
        inter_op_num_threads = 0

    class Meta:
        custom_metadata_map = {"names": names, "version": "8.3.0"} if names else {}

    class Input:
        name, shape = "images", [1, 3, 640, 640]

    class InferenceSession:
        loads = 0

        def __init__(self, path, sess_options=None, providers=None):
            InferenceSession.loads += 1
            if fail_load and fail_load.pop(0):
                raise RuntimeError(f"[ONNXRuntimeError] INVALID_GRAPH : Load model from {path} failed")
            SEEN["providers"] = providers
            SEEN["threads"] = sess_options.intra_op_num_threads

        def get_modelmeta(self):
            return Meta()

        def get_inputs(self):
            return [Input()]

        def run(self, _outputs, feed):
            tensor = feed["images"]
            SEEN["input"] = tensor
            if output is not None:
                return [output]
            out = np.zeros((1, 6, 8400), dtype=np.float32)
            # door at original pixels x 32..64, y 16..48 of a 128x64 image:
            # scale 5, pad_y 160 -> cx 240, cy 320, w 160, h 160.
            out[0, :4, 0] = (240, 320, 160, 160)
            out[0, 4 + 1, 0] = 0.88
            return [out]

    mod.SessionOptions = SessionOptions
    mod.InferenceSession = InferenceSession
    mod.get_available_providers = lambda: ["CPUExecutionProvider"]
    return mod


@pytest.fixture
def model(tmp_path) -> Path:
    path = tmp_path / "private-dir" / "yolo11n.onnx"
    path.parent.mkdir()
    path.write_bytes(b"fake")
    return path


def red_image(w=128, h=64) -> DecodedImage:
    return DecodedImage(w, h, bytes([255, 0, 0]) * (w * h))


def test_onnx_detector_end_to_end_coordinates_and_rgb(monkeypatch, model) -> None:
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime())
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    det = OnnxYoloDetector(model, intra_op_threads=3)
    assert det.labels == frozenset({"person", "door"}) and det.model_version == "yolo11n.onnx@8.3.0"
    assert SEEN["providers"] == ["CPUExecutionProvider"] and SEEN["threads"] == 3
    image = red_image()
    raw = det.detect(image)
    tensor = SEEN["input"]
    assert tensor.shape == (1, 3, 640, 640) and tensor.dtype == np.float32
    assert tensor[0, 0, 320, 320] == pytest.approx(1.0) and tensor[0, 2, 320, 320] == 0.0  # RGB order
    boxes = normalize_detections(raw, allowed_labels=det.labels, width=image.width, height=image.height)
    assert [b.label for b in boxes] == ["door"]
    b = boxes[0].bbox
    assert (b.x_min, b.y_min, b.x_max, b.y_max) == pytest.approx((0.25, 0.25, 0.5, 0.75), abs=1e-3)


def test_onnx_empty_scene_and_malformed_outputs(monkeypatch, model) -> None:
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime(output=np.zeros((1, 6, 8400), np.float32)))
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    assert OnnxYoloDetector(model).detect(red_image()) == []  # empty scene: no detections, not an error
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime(output=np.zeros((1, 9, 10), np.float32)))
    with pytest.raises(ValueError):
        OnnxYoloDetector(model).detect(red_image())  # label-count mismatch -> pipeline marks 'failed'


def test_onnx_load_errors_are_coded_and_path_free(monkeypatch, model) -> None:
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime(fail_load=[True]))
    with pytest.raises(ProviderUnavailable) as exc:
        OnnxYoloDetector(model)
    assert exc.value.reason == "model_load_failed" and "private-dir" not in str(exc.value)
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime(names=""))
    with pytest.raises(ProviderUnavailable) as exc:
        OnnxYoloDetector(model)
    assert exc.value.reason == "labels_missing"
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime())
    with pytest.raises(ProviderUnavailable) as exc:
        OnnxYoloDetector(model, device="cuda")
    assert exc.value.reason == "device_unavailable"
    monkeypatch.delitem(sys.modules, "onnxruntime", raising=False)
    monkeypatch.setattr("builtins.__import__", _block("onnxruntime"))
    with pytest.raises(ProviderUnavailable) as exc:
        OnnxYoloDetector(model)
    assert exc.value.reason == "runtime_not_installed"


def _block(name):
    real = __import__

    def guarded(mod, *a, **kw):
        if mod == name:
            raise ImportError(mod)
        return real(mod, *a, **kw)

    return guarded


def settings_for(model: Path, **kw) -> Settings:
    return Settings(VISION_DETECTOR="yolo_onnx", VISION_DETECTOR_MODEL_PATH=str(model), **kw)


def test_detector_confidence_default_and_environment_override() -> None:
    # Separate the code default from the now-recognized template override (.35).
    assert Settings(_env_file=None).vision_detection_min_confidence == 0.5
    assert Settings().vision_detection_min_confidence == 0.35
    assert Settings(VISION_DETECTOR_MIN_CONFIDENCE=0.61).vision_detection_min_confidence == 0.61


def test_runtime_initialises_once_under_concurrency(monkeypatch, model) -> None:
    fake = fake_onnxruntime()
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    runtime = VisionRuntime(settings_for(model))
    barrier = threading.Barrier(8)
    results = []

    def worker():
        barrier.wait()
        results.append(runtime.pipeline())

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert len({id(p) for p in results}) == 1 and runtime.builds == 1 and fake.InferenceSession.loads == 1
    assert runtime.status()["detector"].state == "ready"
    runtime.shutdown()


def test_runtime_retries_failed_load_after_cooldown(monkeypatch, model) -> None:
    fake = fake_onnxruntime(fail_load=[True])
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    clock = [0.0]
    runtime = VisionRuntime(settings_for(model), monotonic=lambda: clock[0], reload_cooldown_seconds=60)
    first = runtime.pipeline()
    assert first.detector is None and runtime.status()["detector"].reason == "model_load_failed"
    clock[0] = 30
    assert runtime.pipeline() is first and fake.InferenceSession.loads == 1  # inside cooldown: no reload
    clock[0] = 61
    second = runtime.pipeline()
    assert second is not first and second.detector is not None and runtime.status()["detector"].state == "ready"
    clock[0] = 500
    assert runtime.pipeline() is second  # healthy: never rebuilt
    runtime.shutdown()


@pytest.mark.parametrize(
    ("version", "language", "recognition_model", "text"),
    [
        ("3.4.0", "en", "en_PP-OCRv5_mobile_rec", "OPEN"),
        ("3.1.0", "ar", "arabic_PP-OCRv5_mobile_rec", "مخرج"),
    ],
)
def test_paddle_v3_adapter_passes_local_models_and_bgr(
    monkeypatch, tmp_path, version, language, recognition_model, text
) -> None:
    det, rec = tmp_path / "det", tmp_path / "rec"
    det.mkdir()
    rec.mkdir()
    (det / "inference.yml").write_text("Global:\n  model_name: PP-OCRv5_mobile_det\n", encoding="utf-8")
    (rec / "inference.yml").write_text(f"Global:\n  model_name: {recognition_model}\n", encoding="utf-8")
    mod = types.ModuleType("paddleocr")
    mod.__version__ = version
    captured = {}

    class PaddleOCR:
        def __init__(self, **kwargs):
            captured["kwargs"] = kwargs

        def predict(self, array):
            captured["array"] = array
            return [{"res": {"rec_texts": [text, "EXIT"], "rec_scores": [0.9, 0.95],
                             "rec_polys": [np.array([[60, 5], [120, 5], [120, 20], [60, 20]]),
                                           np.array([[5, 40], [50, 40], [50, 55], [5, 55]])]}}]

    mod.PaddleOCR = PaddleOCR
    monkeypatch.setitem(sys.modules, "paddleocr", mod)
    from app.services.vision.adapters import PaddleOcrEngine

    engine = PaddleOcrEngine(language=language, det_model_dir=str(det), rec_model_dir=str(rec))
    assert captured["kwargs"]["text_detection_model_name"] == "PP-OCRv5_mobile_det"
    assert captured["kwargs"]["text_detection_model_dir"] == str(det)
    assert captured["kwargs"]["text_recognition_model_name"] == recognition_model
    assert captured["kwargs"]["text_recognition_model_dir"] == str(rec)
    assert captured["kwargs"]["enable_mkldnn"] is False
    image = red_image()
    raw = engine.read(image, frozenset({language}))
    assert captured["array"][0, 0].tolist() == [0, 0, 255]  # BGR: red pixel -> (B, G, R)
    lines = normalize_ocr(raw, width=128, height=64, config=OcrConfig(languages=frozenset({language})))
    assert [ln.text for ln in lines] == [text, "EXIT"]
    assert engine.model_version.startswith(f"paddleocr-{version}:")
    with pytest.raises(ProviderUnavailable) as exc:
        engine.read(image, frozenset({"en", "ar"}))
    assert exc.value.reason == "language_unavailable"


def test_paddle_v2_adapter_keeps_legacy_model_arguments(monkeypatch, tmp_path) -> None:
    det, rec = tmp_path / "det", tmp_path / "rec"
    det.mkdir()
    rec.mkdir()
    mod = types.ModuleType("paddleocr")
    mod.__version__ = "2.10.0"

    class PaddleOCR:
        def __init__(self, *, lang, det_model_dir, rec_model_dir, use_angle_cls, show_log, **kwargs):
            assert (lang, det_model_dir, rec_model_dir) == ("arabic", str(det), str(rec))
            assert use_angle_cls and not show_log

    mod.PaddleOCR = PaddleOCR
    monkeypatch.setitem(sys.modules, "paddleocr", mod)
    from app.services.vision.adapters import PaddleOcrEngine

    engine = PaddleOcrEngine(language="ar", det_model_dir=str(det), rec_model_dir=str(rec))
    assert engine.languages == frozenset({"ar"})


@pytest.mark.parametrize("count", [0, 1, 2])
@pytest.mark.parametrize("wrapped", [False, True])
@pytest.mark.parametrize("array_texts", [False, True])
def test_paddle_v3_numpy_output_preserves_lines(count, wrapped, array_texts):
    from app.services.vision.adapters import parse_paddle_output

    # Include a zero score: a one-element array must not be treated as absent.
    page = {"rec_texts": np.array(["OPEN", "EXIT"][:count]),
            "rec_scores": np.array([0.0, 0.95][:count]),
            "rec_boxes": np.array([[5, 5, 50, 20], [5, 40, 50, 55]][:count])}
    if not array_texts:
        page["rec_texts"] = page["rec_texts"].tolist()
    output = [{"res": page} if wrapped else page]
    raw = parse_paddle_output(output, language="en")
    assert [line.text for line in raw] == ["OPEN", "EXIT"][:count]
    lines = normalize_ocr(raw, width=128, height=64)
    assert [line.text for line in lines] == (["EXIT"] if count == 2 else [])


def test_paddle_v3_adapter_passes_enable_mkldnn_setting(monkeypatch, tmp_path) -> None:
    det, rec = tmp_path / "det", tmp_path / "rec"
    det.mkdir()
    rec.mkdir()
    mod = types.ModuleType("paddleocr")
    mod.__version__ = "3.4.0"
    captured = {}
    (det / "inference.yml").write_text("Global:\n  model_name: PP-OCRv5_mobile_det\n", encoding="utf-8")
    (rec / "inference.yml").write_text("Global:\n  model_name: en_PP-OCRv5_mobile_rec\n", encoding="utf-8")

    class PaddleOCR:
        def __init__(self, **kwargs):
            captured["kwargs"] = kwargs

        def predict(self, array):
            return []

    mod.PaddleOCR = PaddleOCR
    monkeypatch.setitem(sys.modules, "paddleocr", mod)
    from app.services.vision.adapters import PaddleOcrEngine

    PaddleOcrEngine(language="en", det_model_dir=str(det), rec_model_dir=str(rec), enable_mkldnn=True)
    assert captured["kwargs"]["enable_mkldnn"] is True
