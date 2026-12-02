"""Visual memory: rebuild evidence from SQL rows, time ranges, keyset pagination.

The PostgreSQL path uses a row-storing fake connection (no database is
installed). It checks that INSERT and SELECT column orders agree and that every
read is session-scoped. It does NOT prove the SQL runs on PostgreSQL.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.schemas.evidence import (
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
    OcrLine,
)
from app.schemas.sessions import ConsentRecord
from app.services.memory.visual_memory import (
    INSERT_DETECTION,
    INSERT_OBSERVATION,
    INSERT_OCR,
    RECENT_DETECTIONS,
    RECENT_OBSERVATIONS,
    RECENT_OCR,
    InMemoryVisualMemory,
    PostgresVisualMemory,
)

NOW = datetime(2026, 11, 10, 3, 0, tzinfo=timezone.utc)
BOX = BoundingBox(x_min=0.1, y_min=0.2, x_max=0.3, y_max=0.4)


class RowStore:
    """Stores inserted rows by table and answers the RECENT_* queries."""

    def __init__(self) -> None:
        self.obs: dict[UUID, tuple] = {}
        self.dets: list[tuple] = []
        self.ocr: list[tuple] = []
        self.reads: list[tuple[str, tuple]] = []

    @contextmanager
    def transaction(self):
        yield

    def execute(self, sql, params=()):
        if sql == INSERT_OBSERVATION:
            if params[0] in self.obs:
                return []
            self.obs[params[0]] = params
            return [(params[0],)]
        if sql == INSERT_DETECTION:
            self.dets.append(params)
            return []
        if sql == INSERT_OCR:
            self.ocr.append(params)
            return []
        self.reads.append((sql, params))
        if sql == RECENT_OBSERVATIONS:
            sid, since, before, now, cutoff, limit = params
            rows = [o for o in self.obs.values()
                    if o[1] == sid and since <= o[2] < before and o[4] > now and o[2] > cutoff]
            rows.sort(key=lambda o: (o[2], str(o[0])), reverse=True)
            # Exercise the seven-column rolling-upgrade reconstruction path.
            # observation_id, captured_at, pipeline_version, width, height, det_status, ocr_status
            return [(o[0], o[2], o[5], o[6], o[7], o[8], o[9]) for o in rows[:limit]]
        if sql == RECENT_DETECTIONS:
            sid, ids = params
            # detection insert: (id, obs, sid, label, conf, x0, y0, x1, y1, provider, version)
            return [(d[1], d[3], d[4], d[5], d[6], d[7], d[8], d[9], d[10]) for d in self.dets if d[2] == sid and d[1] in ids]
        if sql == RECENT_OCR:
            sid, ids = params
            # ocr insert: (id, obs, sid, text, lang, conf, x0, y0, x1, y1, provider, version)
            return [(t[1], t[3], t[4], t[5], t[6], t[7], t[8], t[9], t[10], t[11]) for t in self.ocr if t[2] == sid and t[1] in ids]
        raise AssertionError("unexpected SQL")


def consent() -> ConsentRecord:
    return ConsentRecord(policy_version="v1", camera=True, recorded_at=NOW)


def evidence(sid: UUID, minutes_ago: int, labels=("door",), texts=("EXIT",)) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=sid,
        captured_at=NOW - timedelta(minutes=minutes_ago),
        detections=[ObjectDetection(label=label, confidence=0.8, bbox=BOX) for label in labels],
        ocr_lines=[OcrLine(text=t, confidence=0.9, language="en", bbox=BOX) for t in texts],
        provenance=EvidenceProvenance(
            pipeline_version="vision-pipeline/0.2",
            processed_width=640,
            processed_height=480,
            detection=AnalysisRun(provider="yolo-onnx", model_version="yolo11n.onnx", status="ok"),
            ocr=AnalysisRun(provider="paddleocr", model_version="v5", status="ok"),
        ),
    )


def put(memory, ev) -> None:
    memory.record(ev, consent=consent(), session_active=True, retention=timedelta(hours=1), now=NOW)


@pytest.mark.parametrize("make", [lambda: PostgresVisualMemory(RowStore(), clock=lambda: NOW), InMemoryVisualMemory])
def test_round_trip_time_range_and_pagination(make) -> None:
    memory = make()
    a, b = uuid4(), uuid4()
    frames = [evidence(a, m) for m in (1, 5, 10, 20)]
    for ev in frames:
        put(memory, ev)
    put(memory, evidence(b, 2, labels=("cat",)))

    first = memory.recent(a, limit=2)
    assert [f.frame_id for f in first] == [frames[0].frame_id, frames[1].frame_id]
    second = memory.recent(a, limit=2, before=first[-1].captured_at)
    assert [f.frame_id for f in second] == [frames[2].frame_id, frames[3].frame_id]
    window = memory.recent(a, since=NOW - timedelta(minutes=11), before=NOW - timedelta(minutes=2))
    assert [f.frame_id for f in window] == [frames[1].frame_id, frames[2].frame_id]
    assert {d.label for f in memory.recent(a) for d in f.detections} == {"door"}  # no cross-session rows

    rebuilt = first[0]
    assert rebuilt.detections[0].label == "door" and rebuilt.detections[0].bbox == BOX
    assert rebuilt.ocr_lines[0].text == "EXIT" and rebuilt.ocr_lines[0].language == "en"
    assert rebuilt.provenance.detection.provider == "yolo-onnx"
    assert rebuilt.provenance.ocr.model_version == "v5"
    assert rebuilt.storage_ref is None


def test_postgres_reads_are_session_scoped_and_parameterised() -> None:
    store = RowStore()
    memory = PostgresVisualMemory(store, clock=lambda: NOW)
    sid = uuid4()
    put(memory, evidence(sid, 1))
    memory.recent(sid, limit=500)
    for sql, params in store.reads:
        assert "session_id = %s" in sql and params[0] == sid
        assert "{" not in sql and str(sid) not in sql
    assert store.reads[0][1][-1] == 100  # limit is clamped


def test_postgres_empty_step_reports_unknown_provider() -> None:
    memory = PostgresVisualMemory(RowStore(), clock=lambda: NOW)
    sid = uuid4()
    put(memory, evidence(sid, 1, labels=(), texts=()))
    frame = memory.recent(sid)[0]
    assert frame.detections == [] and frame.provenance.detection.provider == "unknown"
    assert frame.provenance.detection.status == "ok"
