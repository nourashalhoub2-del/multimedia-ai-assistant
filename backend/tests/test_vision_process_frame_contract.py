"""Task 23 — ``process_frame()`` unified interface and api-contract §2.4 JSON shape.

These tests use FAKE detectors/OCR/embedders and/or injected ONNX fakes. They prove
the unified call path and ``FrameEvidence`` serialization. They do **not** verify
Tasks **19** (YOLO), **20** (PaddleOCR), or **22** (OpenCLIP) with real weights.
"""

from __future__ import annotations

import json
import re
import sys
import types
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.schemas.evidence import FrameEvidence
from app.schemas.sessions import ConsentRecord
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.session_frame import process_session_frame
from tests.test_vision_pipeline import FakeDecoder, FakeDetector, FakeOcr, consent, png
from tests.test_vision_pipeline_embeddings import _FakeEmbedder

np = pytest.importorskip("numpy")

NOW = datetime(2026, 11, 10, 1, 0, tzinfo=timezone.utc)
SESSION_ID = uuid.UUID("7c9e6679-7425-40de-944b-e07fc1f90ae7")
# Contract doc example UUID is not v4; use a fixed RFC-4122 v4 for deterministic tests.
FRAME_ID = uuid.UUID("a1b2c3d4-e5f6-4789-a13c-ef1234567890")
ISO_Z = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")


def _pipeline(**kwargs) -> VisionPipeline:
    kwargs.setdefault("decoder", FakeDecoder())
    return VisionPipeline(clock=lambda: NOW, **kwargs)


def _run(pipeline: VisionPipeline, **overrides):
    args = dict(
        session_id=SESSION_ID,
        consent=consent(),
        session_active=True,
        captured_at=NOW - timedelta(seconds=1),
        image_bytes=png(64, 48),
    )
    args.update(overrides)
    return process_session_frame(pipeline, **args)


def _assert_contract_section_2_4(payload: dict) -> None:
    """Required and nested shapes from docs/api-contract.md §2.4 (public field set)."""
    for key in ("frame_id", "session_id", "captured_at", "ocr_lines", "detections"):
        assert key in payload
    assert isinstance(payload["frame_id"], str)
    assert isinstance(payload["session_id"], str)
    assert ISO_Z.match(payload["captured_at"]) or payload["captured_at"].endswith("+00:00"), payload[
        "captured_at"
    ]
    assert payload["storage_ref"] is None
    assert isinstance(payload["ocr_lines"], list)
    assert isinstance(payload["detections"], list)
    for line in payload["ocr_lines"]:
        assert isinstance(line["text"], str)
        assert 0.0 <= line["confidence"] <= 1.0
        box = line["bbox"]
        for coord in ("x_min", "y_min", "x_max", "y_max"):
            assert 0.0 <= box[coord] <= 1.0
        assert box["coordinate_space"] == "normalized_image"
    for det in payload["detections"]:
        assert isinstance(det["label"], str)
        assert 0.0 <= det["confidence"] <= 1.0
        assert det["bbox"]["coordinate_space"] == "normalized_image"


def test_process_session_frame_matches_pipeline_call(monkeypatch) -> None:
    monkeypatch.setattr("app.services.vision.pipeline.uuid4", lambda: FRAME_ID)
    from app.services.vision.providers import RawDetection, RawOcrLine

    pipeline = _pipeline(
        detector=FakeDetector([RawDetection("door", 0.76, (13, 5, 51, 45))]),
        ocr=FakeOcr([RawOcrLine("EXIT", 0.91, (22, 5, 35, 9), language="en")]),
        embedder=_FakeEmbedder(),
    )
    result = _run(pipeline)
    assert result.status == "complete"
    assert result.evidence is not None
    assert result.evidence.frame_id == FRAME_ID
    assert result.evidence.session_id == SESSION_ID


def test_frame_evidence_json_matches_contract_2_4(monkeypatch) -> None:
    monkeypatch.setattr("app.services.vision.pipeline.uuid4", lambda: FRAME_ID)
    from app.services.vision.providers import RawDetection, RawOcrLine

    pipeline = _pipeline(
        detector=FakeDetector([RawDetection("door", 0.76, (13, 5, 51, 45))]),
        ocr=FakeOcr([RawOcrLine("EXIT", 0.91, (22, 5, 35, 9), language="en")]),
    )
    result = _run(pipeline)
    evidence = result.evidence
    assert evidence is not None
    raw_json = evidence.model_dump_json()
    payload = json.loads(raw_json)
    _assert_contract_section_2_4(payload)
    for line in payload["ocr_lines"]:
        assert line["text"] == "EXIT" and line.get("language") == "en"
    assert payload["detections"][0]["label"] == "door"
    round_trip = FrameEvidence.model_validate_json(raw_json)
    assert round_trip.frame_id == FRAME_ID


def test_unified_process_frame_all_fake_steps_without_real_models(monkeypatch) -> None:
    """Detection + OCR + embedding in one call; still fake runtimes only."""
    monkeypatch.setattr("app.services.vision.pipeline.uuid4", lambda: FRAME_ID)
    pipeline = _pipeline(
        detector=FakeDetector(),
        ocr=FakeOcr(),
        embedder=_FakeEmbedder(),
    )
    result = _run(pipeline)
    assert result.status == "complete"
    ev = result.evidence
    assert ev is not None
    assert ev.provenance is not None
    assert ev.provenance.detection.status == "ok"
    assert ev.provenance.ocr.status == "ok"
    assert ev.provenance.embedding is not None and ev.provenance.embedding.status == "ok"
    assert ev.clip_embedding is not None and len(ev.clip_embedding) == 512
    assert ev.clip_embedding_id == str(FRAME_ID)


def test_vision_runtime_process_session_frame_via_fake_onnx(monkeypatch, tmp_path: Path) -> None:
    """Task 23 through :class:`VisionRuntime` — fake ONNX only, not real YOLO weights."""
    from app.config import Settings
    from app.services.vision.factory import VisionRuntime
    from tests.test_vision_providers_fake_runtime import fake_onnxruntime, settings_for

    model = tmp_path / "yolo11n.onnx"
    model.write_bytes(b"fake")
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_onnxruntime())
    runtime = VisionRuntime(settings_for(model))
    try:
        pipeline = runtime.pipeline()
        result = process_session_frame(
            pipeline,
            session_id=SESSION_ID,
            consent=ConsentRecord(policy_version="v1", camera=True, recorded_at=NOW),
            session_active=True,
            captured_at=datetime.now(timezone.utc) - timedelta(seconds=2),
            image_bytes=png(128, 64),
        )
    finally:
        runtime.shutdown()
    assert result.status in ("complete", "partial")
    assert result.evidence is not None
    assert result.evidence.detections
    assert result.evidence.provenance is not None
    assert result.evidence.provenance.detection.status == "ok"
    _assert_contract_section_2_4(json.loads(result.evidence.model_dump_json()))
