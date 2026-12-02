"""Opt-in REAL model smoke tests (object detection / OCR).

SKIPPED BY DEFAULT in normal CI/backend venv (no PaddleOCR wheels).

Enable (absolute local paths; nothing is downloaded):
    VIEWSENSE_REAL_YOLO_ONNX=C:\\models\\yolo11n.onnx
    VIEWSENSE_REAL_OCR_DET_DIR=C:\\viewsense-models\\ocr\\det
    VIEWSENSE_REAL_OCR_REC_DIR=C:\\viewsense-models\\ocr\\rec
    VIEWSENSE_REAL_OCR_TEXTLINE_DIR=C:\\viewsense-models\\ocr\\textline_ori
    PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True

Run from the **isolated OCR venv** with backend on PYTHONPATH (see docs/vision-model-setup.md).
"""

from __future__ import annotations

import io
import os
import time
import unicodedata
from pathlib import Path
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("PIL")
pytest.importorskip("numpy")
from PIL import Image, ImageDraw  # noqa: E402

from app.schemas.evidence import FrameEvidence
from app.schemas.sessions import ConsentRecord
from app.services.vision.decoder import PillowDecoder  # noqa: E402
from app.services.vision.image_validation import ImageLimits, validate_image  # noqa: E402
from app.services.vision.ocr_metrics import character_error_rate, normalize_for_cer, ocr_lines_to_text
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.preprocessing import plan_preprocessing  # noqa: E402
from app.services.vision.providers import OcrConfig, normalize_detections, normalize_ocr  # noqa: E402
from tests.fixtures.ocr_render import load_ocr_en_fixtures, render_fixture_by_id, render_ocr_case
from tests.ocr_real_support import build_paddle_engine, ocr_env_ready, require_real_ocr

pytestmark = [pytest.mark.integration, pytest.mark.real_ocr]

YOLO = os.environ.get("VIEWSENSE_REAL_YOLO_ONNX", "")
SCENE = os.environ.get("VIEWSENSE_REAL_SCENE_IMAGE", "")


def _decode(data: bytes):
    image = validate_image(data, limits=ImageLimits(max_bytes=16 * 1024 * 1024))
    return PillowDecoder().decode(data, plan_preprocessing(image, max_side=1280))


def _sign(text: str = "EXIT") -> bytes:
    img = Image.new("RGB", (640, 320), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((40, 120), text, fill=(0, 0, 0), font_size=120)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _ocr_lines_from_png(engine, png: bytes):
    image = _decode(png)
    raw = engine.read(image, frozenset({"en"}))
    return normalize_ocr(raw, width=image.width, height=image.height, config=OcrConfig()), image


@pytest.mark.skipif(not YOLO, reason="VIEWSENSE_REAL_YOLO_ONNX not set (no local model)")
def test_real_yolo_onnx_runs_and_respects_contract() -> None:
    pytest.importorskip("onnxruntime")
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    detector = OnnxYoloDetector(YOLO)
    image = _decode(_sign())
    started = time.perf_counter()
    raw = detector.detect(image)
    latency = time.perf_counter() - started
    detections = normalize_detections(raw, allowed_labels=detector.labels, width=image.width, height=image.height)
    assert all(d.label in detector.labels for d in detections)
    print(f"yolo-onnx: {len(detections)} detections, {latency * 1000:.0f} ms on CPU")


@pytest.mark.skipif(not (YOLO and SCENE), reason="real scene fixture not configured")
def test_real_yolo_onnx_on_scene_fixture() -> None:
    pytest.importorskip("onnxruntime")
    from app.services.vision.onnx_yolo import OnnxYoloDetector

    detector = OnnxYoloDetector(YOLO)
    image = _decode(Path(SCENE).read_bytes())
    detections = normalize_detections(
        detector.detect(image), allowed_labels=detector.labels, width=image.width, height=image.height
    )
    expected = os.environ.get("VIEWSENSE_REAL_SCENE_EXPECT_LABEL")
    if expected:
        assert expected in {d.label for d in detections}


@pytest.mark.skipif(not ocr_env_ready(), reason="PaddleOCR model dirs not set")
def test_real_paddleocr_reads_a_rendered_sign() -> None:
    require_real_ocr()
    engine = build_paddle_engine()
    lines, _ = _ocr_lines_from_png(engine, _sign("EXIT"))
    assert any("EXIT" in line.text.upper() for line in lines)
    blank_lines, _ = _ocr_lines_from_png(engine, _sign(""))
    assert blank_lines == []


@pytest.mark.skipif(not ocr_env_ready(), reason="PaddleOCR model dirs not set")
def test_real_paddleocr_t02_exit_confidence() -> None:
    """Testing plan T02: EXIT visible with confidence at or above threshold."""
    require_real_ocr()
    meta = load_ocr_en_fixtures()
    threshold = float(meta["t02_exit_min_confidence"])
    engine = build_paddle_engine()
    case = next(c for c in meta["cases"] if c["id"] == "exit_sign")
    lines, _ = _ocr_lines_from_png(engine, render_ocr_case(case))
    hits = [ln for ln in lines if "EXIT" in ln.text.upper()]
    assert hits, lines
    assert hits[0].confidence >= threshold
    assert 0.0 <= hits[0].bbox.x_min <= 1.0 and 0.0 <= hits[0].bbox.y_max <= 1.0


@pytest.mark.skipif(not ocr_env_ready(), reason="PaddleOCR model dirs not set")
def test_real_paddleocr_fixture_cer_suite() -> None:
    """Measure the generated-sign baseline from real pipeline evidence."""
    require_real_ocr()
    started = time.perf_counter()
    engine = build_paddle_engine()
    print(f"ocr-engine init_ms={(time.perf_counter() - started) * 1000:.1f}")
    now = datetime.now(timezone.utc)
    pipeline = VisionPipeline(ocr=engine, decoder=PillowDecoder(), clock=lambda: now)
    consent = ConsentRecord(policy_version="test", camera=True, recorded_at=now)
    session_id = uuid4()
    edits = reference_chars = 0
    for case in load_ocr_en_fixtures()["cases"]:
        result = pipeline.process_frame(
            session_id=session_id,
            consent=consent,
            session_active=True,
            captured_at=now,
            image_bytes=render_ocr_case(case),
            declared_mime="image/png",
        )
        evidence = result.evidence
        assert evidence is not None, result.issues
        assert evidence.provenance is not None and evidence.provenance.ocr.status == "ok", result.issues
        lines = evidence.ocr_lines
        reference = case["reference"]
        recognized = ocr_lines_to_text(lines)
        cer = character_error_rate(reference=reference, hypothesis=recognized)
        print(
            f"ocr-cer {case['id']}: expected={reference!r} recognized={recognized!r} "
            f"cer={cer:.4f} ocr_ms={result.timings_ms['ocr']:.1f} "
            f"lines={[line.model_dump() for line in lines]}"
        )
        if case.get("expect_empty"):
            assert lines == [], case["id"]
            continue
        assert lines and cer <= float(case["max_cer"]), (case["id"], cer, reference)
        for line in lines:
            assert line.text and line.language == "en"
            assert pipeline.ocr_config.min_confidence <= line.confidence <= 1.0
            assert line.bbox.coordinate_space == "normalized_image"
            assert 0.0 <= line.bbox.x_min < line.bbox.x_max <= 1.0
            assert 0.0 <= line.bbox.y_min < line.bbox.y_max <= 1.0
        chars = len(normalize_for_cer(reference))
        edits += round(cer * chars)
        reference_chars += chars
    print(f"ocr-cer aggregate: {edits}/{reference_chars} = {edits / reference_chars:.4f}")


@pytest.mark.skipif(not ocr_env_ready(), reason="PaddleOCR model dirs not set")
def test_real_paddleocr_ocr_line_contract_for_frame_evidence() -> None:
    require_real_ocr()
    engine = build_paddle_engine()
    case = next(c for c in load_ocr_en_fixtures()["cases"] if c["id"] == "exit_sign")
    lines, image = _ocr_lines_from_png(engine, render_ocr_case(case))
    evidence = FrameEvidence(
        frame_id=uuid4(),
        session_id=uuid4(),
        captured_at=datetime.now(timezone.utc),
        ocr_lines=lines,
    )
    assert evidence.ocr_lines and evidence.ocr_lines[0].text
    assert evidence.ocr_lines[0].confidence >= 0.0


@pytest.mark.skipif(not ocr_env_ready(), reason="PaddleOCR model dirs not set")
def test_real_paddleocr_upload_answers_english_sign(monkeypatch: pytest.MonkeyPatch) -> None:
    """Real English OCR reaches button, typed and voice reading with grounded answers.

    Speech providers are fakes; PaddleOCR uses the installed local CPU models.
    """
    textline_dir = os.environ.get("VIEWSENSE_REAL_OCR_TEXTLINE_DIR")
    if not textline_dir:
        pytest.skip("VIEWSENSE_REAL_OCR_TEXTLINE_DIR is required for offline HTTP OCR")
    require_real_ocr()

    from app.api.deps import get_memory_store, get_speech_runtime, get_speech_runtime_optional
    from app.config import get_settings
    from app.main import create_app
    from app.services.storage.memory_store import MemoryStore
    from tests.test_frame_ingestion_api import send
    from tests.test_voice_questions import FakeRuntime, FakeStt, FakeTts, post, start

    settings = {
        "APP_ENV": "development",
        "SESSION_AUTH_MODE": "enforced",
        "SESSION_REGISTRY_BACKEND": "memory",
        "SESSION_STORE_BACKEND": "memory",
        "VISUAL_MEMORY_BACKEND": "memory",
        "FRAME_INGESTION_ENABLED": "true",
        "FRAME_INGEST_WORKER_ENABLED": "false",
        "VLM_PROVIDER": "grounded",
        "MEDIA_STREAMING_ENABLED": "false",
        "LIVEKIT_ROOM_CONTROL": "none",
        "LIVEKIT_FRAME_SAMPLER_ENABLED": "false",
        "INTERNAL_FRAME_PROCESS_ENABLED": "false",
        "VOICE_QUESTIONS_ENABLED": "true",
        "VISION_DETECTOR": "none",
        "EMBEDDING_PROVIDER": "none",
        "VISION_OCR": "paddleocr",
        "VISION_OCR_LANGUAGE": "en",
        "VISION_OCR_ENABLE_MKLDNN": "false",
        "VISION_OCR_DET_MODEL_DIR": os.environ["VIEWSENSE_REAL_OCR_DET_DIR"],
        "VISION_OCR_REC_MODEL_DIR": os.environ["VIEWSENSE_REAL_OCR_REC_DIR"],
        "VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR": textline_dir,
    }
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    try:
        app = create_app()
        stt = FakeStt()
        stt.text = "Read the text"
        speech = FakeRuntime(stt, FakeTts())
        app.dependency_overrides[get_speech_runtime] = lambda: speech
        app.dependency_overrides[get_speech_runtime_optional] = lambda: speech
        with TestClient(app) as client:
            session_id, auth = start(client)
            token = auth["Authorization"].removeprefix("Bearer ")
            upload = send(
                client, session_id, token, data=render_fixture_by_id("exit_sign"),
                captured=datetime.now(timezone.utc).isoformat(),
            )
            assert upload.status_code == 200, upload.text
            body = upload.json()
            assert body["stored"] and body["ocr_status"] == "ok", body
            frame_id = UUID(body["frame_id"])

            store = get_memory_store()
            assert isinstance(store, MemoryStore)
            evidence, = store.list_recent_frame_evidence(UUID(session_id))
            assert evidence.frame_id == frame_id
            assert evidence.provenance is not None and evidence.provenance.ocr.provider == "paddleocr"
            line, = evidence.ocr_lines
            assert line.text == "EXIT" and line.language == "en"
            assert load_ocr_en_fixtures()["t02_exit_min_confidence"] <= line.confidence <= 1.0
            box = line.bbox
            assert box.coordinate_space == "normalized_image"
            assert 0 <= box.x_min < box.x_max <= 1
            assert 0 <= box.y_min < box.y_max <= 1
            assert body["ocr_lines"] == [line.model_dump(mode="json")]

            button = client.post(f"/api/v1/sessions/{session_id}/read-text", headers=auth)
            assert button.status_code == 200, button.text
            assert button.json()["ocr_lines"] == body["ocr_lines"]

            voice = post(client, session_id, auth, speak="false")
            assert voice.status_code == 200, voice.text
            assert "EXIT" in voice.json()["answer"]["answer_text"], voice.json()
            assert voice.json()["answer"]["evidence_refs"][0]["ocr_snippets"] == ["EXIT"]

            response = client.post(
                "/api/v1/questions",
                headers={"Authorization": f"Bearer {token}"},
                json={"session_id": session_id, "question_text": "What does the sign say?", "language": "en"},
            )
            assert response.status_code == 200, response.text
            answer = response.json()
            assert "EXIT" in answer["answer_text"], answer
            citation, = answer["evidence_refs"]
            assert UUID(citation["frame_id"]) == frame_id
            assert citation["ocr_snippets"] == ["EXIT"]
            print(f"Task 36 OCR upload frame_id={frame_id} cited_frame_id={citation['frame_id']}")
    finally:
        get_settings.cache_clear()


@pytest.mark.skipif(
    not os.environ.get("VIEWSENSE_REAL_OCR_AR_REC_DIR"), reason="Arabic recognizer path not set"
)
def test_real_paddleocr_arabic_fixture_baseline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Task 21 / T03: score fixed Arabic signs from real CPU pipeline evidence."""
    from app.services.vision.adapters import PaddleOcrEngine
    from app.services.vision.providers import is_rtl_text

    model_dirs = {}
    for key in ("DET_DIR", "AR_REC_DIR", "TEXTLINE_DIR"):
        variable = f"VIEWSENSE_REAL_OCR_{key}"
        directory = os.environ.get(variable)
        assert directory, f"{variable} is required for offline Arabic OCR"
        path = Path(directory)
        assert path.is_absolute() and path.is_dir(), variable
        for filename in ("inference.yml", "inference.json", "inference.pdiparams"):
            assert (path / filename).is_file(), f"{variable} is missing {filename}"
        model_dirs[key] = directory

    monkeypatch.setenv("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
    pytest.importorskip("paddleocr")
    import yaml

    config_path = Path(model_dirs["AR_REC_DIR"]) / "inference.yml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert config["Global"]["model_name"] == "arabic_PP-OCRv5_mobile_rec"
    engine = PaddleOcrEngine(
        language="ar",
        det_model_dir=model_dirs["DET_DIR"],
        rec_model_dir=model_dirs["AR_REC_DIR"],
        textline_orientation_model_dir=model_dirs["TEXTLINE_DIR"],
        enable_mkldnn=False,
    )
    now = datetime.now(timezone.utc)
    pipeline = VisionPipeline(
        ocr=engine, decoder=PillowDecoder(), clock=lambda: now,
        ocr_config=OcrConfig(languages=frozenset({"ar"})),
    )
    consent = ConsentRecord(policy_version="test", camera=True, recorded_at=now)
    session_id = uuid4()
    fixtures = Path(__file__).resolve().parents[1] / "fixtures"
    cases = (
        ("ocr_ar_exit.png", "مخرج الطوارئ"),
        ("ocr_ar_order.png", "الدخول الخروج الاستقبال"),
    )
    print(f"Arabic OCR CPU model={engine.model_version}")
    edits = reference_chars = 0
    for filename, expected in cases:
        result = pipeline.process_frame(
            session_id=session_id, consent=consent, session_active=True, captured_at=now,
            image_bytes=(fixtures / filename).read_bytes(), declared_mime="image/png",
        )
        evidence = result.evidence
        assert evidence is not None and evidence.provenance is not None, result.issues
        run = evidence.provenance.ocr
        assert (run.status, run.provider, run.model_version) == ("ok", engine.name, engine.model_version)
        lines = evidence.ocr_lines
        actual = ocr_lines_to_text(lines)
        reference = normalize_for_cer(unicodedata.normalize("NFKC", expected))
        hypothesis = normalize_for_cer(unicodedata.normalize("NFKC", actual))
        cer = character_error_rate(reference=reference, hypothesis=hypothesis)
        print(
            f"{filename} expected={expected!r} actual={actual!r} "
            f"cer={cer:.4f} ocr_ms={result.timings_ms['ocr']:.1f} "
            f"lines={[line.model_dump() for line in lines]}"
        )
        assert lines and is_rtl_text(actual)
        for line in lines:
            assert line.language == "ar"
            assert pipeline.ocr_config.min_confidence <= line.confidence <= 1.0
            box = line.bbox
            assert box.coordinate_space == "normalized_image"
            assert 0 <= box.x_min < box.x_max <= 1 and 0 <= box.y_min < box.y_max <= 1
        if filename == "ocr_ar_order.png":
            right, left, bottom = (line.bbox for line in lines)
            assert left.x_max <= right.x_min
            assert min(left.y_max, right.y_max) > max(left.y_min, right.y_min)
            assert bottom.y_min >= max(left.y_max, right.y_max)
        edits += round(cer * len(reference))
        reference_chars += len(reference)
    aggregate_cer = edits / reference_chars
    print(f"Arabic generated-sign CER: {edits}/{reference_chars} = {aggregate_cer:.4f}")
    assert aggregate_cer <= 0.15  # Fixture baseline, separate from the product accuracy gate.
