"""Task 24 — Frame metadata persistence (fake providers; no model weights)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection, OcrLine
from app.schemas.sessions import ConsentRecord
from app.services.memory.visual_memory import InMemoryVisualMemory, VisualMemoryRefused
from app.services.storage.memory_store import MemoryStore
from app.services.vision.frame_persistence import persist_frame_metadata

NOW = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)
BOX = BoundingBox(x_min=0.2, y_min=0.1, x_max=0.5, y_max=0.3)
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)
RETENTION = timedelta(hours=1)


def _evidence(session_id, *, frame_id=None, ocr=True, embed=False) -> FrameEvidence:
    fid = frame_id or uuid4()
    emb = None
    emb_run = AnalysisRun(provider="none", status="unavailable")
    clip_id = None
    if embed:
        emb = [1.0] + [0.0] * 511
        emb_run = AnalysisRun(provider="fake-clip", model_version="v1", status="ok")
        clip_id = str(fid)
    return FrameEvidence(
        frame_id=fid,
        session_id=session_id,
        captured_at=NOW,
        quality_score=0.77,
        ocr_lines=[OcrLine(text="EXIT", confidence=0.9, language="en", bbox=BOX)] if ocr else [],
        detections=[ObjectDetection(label="door", confidence=0.8, bbox=BOX)],
        storage_ref=None,
        clip_embedding=emb,
        clip_embedding_id=clip_id,
        provenance=EvidenceProvenance(
            pipeline_version="vision-pipeline/0.3",
            processed_width=64,
            processed_height=48,
            detection=AnalysisRun(provider="fake-det", model_version="v1", status="ok"),
            ocr=AnalysisRun(provider="fake-ocr", model_version="v1", status="ok" if ocr else "unavailable"),
            embedding=emb_run,
        ),
    )


def test_persist_returns_frame_id_via_store_and_memory() -> None:
    sid = uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()
    ev = _evidence(sid)
    assert persist_frame_metadata(
        store=store,
        memory=memory,
        evidence=ev,
        expected_session_id=sid,
        consent=CONSENT,
        session_active=True,
        retention=RETENTION,
        now=NOW,
    )
    frames = store.list_frames(sid)
    assert frames.frames[0].frame_id == ev.frame_id
    assert frames.frames[0].quality_score == pytest.approx(0.77)
    recent = memory.recent(sid, limit=5)
    assert recent[0].frame_id == ev.frame_id and recent[0].storage_ref is None


def test_session_mismatch_is_refused() -> None:
    sid, other = uuid4(), uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()
    with pytest.raises(VisualMemoryRefused, match="does not belong"):
        persist_frame_metadata(
            store=store,
            memory=memory,
            evidence=_evidence(other),
            expected_session_id=sid,
            consent=CONSENT,
            session_active=True,
            retention=RETENTION,
            now=NOW,
        )
    assert store.list_frames(sid).frames == []


def test_without_camera_consent_nothing_is_stored() -> None:
    sid = uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()
    with pytest.raises(VisualMemoryRefused):
        persist_frame_metadata(
            store=store,
            memory=memory,
            evidence=_evidence(sid),
            expected_session_id=sid,
            consent=ConsentRecord(policy_version="t", camera=False, recorded_at=NOW),
            session_active=True,
            retention=RETENTION,
            now=NOW,
        )
    assert store.list_frames(sid).frames == []


def test_idempotent_retry_does_not_duplicate_frames() -> None:
    sid = uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()
    ev = _evidence(sid)
    assert persist_frame_metadata(
        store=store, memory=memory, evidence=ev, expected_session_id=sid,
        consent=CONSENT, session_active=True, retention=RETENTION, now=NOW,
    )
    assert persist_frame_metadata(
        store=store, memory=memory, evidence=ev, expected_session_id=sid,
        consent=CONSENT, session_active=True, retention=RETENTION, now=NOW,
    )
    assert len(store.list_frames(sid).frames) == 1
    assert len(memory.recent(sid, limit=10)) == 1


def test_missing_ocr_lines_still_persist_detection_metadata() -> None:
    sid = uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()
    ev = _evidence(sid, ocr=False)
    ev.provenance.ocr = AnalysisRun(provider="none", status="unavailable")
    persist_frame_metadata(
        store=store, memory=memory, evidence=ev, expected_session_id=sid,
        consent=CONSENT, session_active=True, retention=RETENTION, now=NOW,
    )
    listed = store.list_frames(sid).frames[0]
    assert listed.detection_preview == ["door"] and listed.ocr_preview == []


def test_session_isolation_in_memory_and_store() -> None:
    a, b = uuid4(), uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()
    ev_a, ev_b = _evidence(a), _evidence(b, ocr=False)
    persist_frame_metadata(
        store=store, memory=memory, evidence=ev_a, expected_session_id=a,
        consent=CONSENT, session_active=True, retention=RETENTION, now=NOW,
    )
    persist_frame_metadata(
        store=store, memory=memory, evidence=ev_b, expected_session_id=b,
        consent=CONSENT, session_active=True, retention=RETENTION, now=NOW,
    )
    assert len(store.list_frames(a).frames) == 1
    assert store.list_frames(b).frames[0].frame_id == ev_b.frame_id
    assert len(memory.search(a, "door", limit=5)) == 1
    assert memory.search(a, "door", limit=5)[0].frame_id == ev_a.frame_id
    assert memory.search(b, "EXIT", limit=5) == []


def test_embedding_metadata_persisted_in_memory() -> None:
    sid = uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()
    ev = _evidence(sid, embed=True)
    persist_frame_metadata(
        store=store, memory=memory, evidence=ev, expected_session_id=sid,
        consent=CONSENT, session_active=True, retention=RETENTION, now=NOW,
    )
    stored = memory.recent(sid, limit=1)[0]
    assert stored.clip_embedding_id == str(ev.frame_id)
    assert stored.clip_embedding is not None and len(stored.clip_embedding) == 512


def test_database_failure_does_not_write_session_store() -> None:
    sid = uuid4()
    store, memory = MemoryStore(), InMemoryVisualMemory()

    class BrokenMemory(InMemoryVisualMemory):
        def record(self, *args, **kwargs):
            raise RuntimeError("simulated database down")

    with pytest.raises(RuntimeError, match="simulated"):
        persist_frame_metadata(
            store=store,
            memory=BrokenMemory(),
            evidence=_evidence(sid),
            expected_session_id=sid,
            consent=CONSENT,
            session_active=True,
            retention=RETENTION,
            now=NOW,
        )
    assert store.list_frames(sid).frames == []


def test_storage_ref_with_media_is_refused() -> None:
    sid = uuid4()
    ev = _evidence(sid)
    ev.storage_ref = "must-not-store"
    with pytest.raises(VisualMemoryRefused):
        persist_frame_metadata(
            store=MemoryStore(),
            memory=InMemoryVisualMemory(),
            evidence=ev,
            expected_session_id=sid,
            consent=CONSENT,
            session_active=True,
            retention=RETENTION,
            now=NOW,
        )
