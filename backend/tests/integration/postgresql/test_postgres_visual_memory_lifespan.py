"""Task 24: app lifespan with VISUAL_MEMORY_BACKEND=postgres (opt-in)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from app.schemas.evidence import (
    AnalysisRun,
    BoundingBox,
    EvidenceProvenance,
    FrameEvidence,
    ObjectDetection,
)
from app.schemas.sessions import ConsentRecord
pytestmark = pytest.mark.postgresql

NOW = datetime(2026, 11, 11, 15, 0, tzinfo=timezone.utc)
BOX = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.4, y_max=0.4)


def test_app_starts_with_postgres_visual_memory(pg_migrated: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VISUAL_MEMORY_BACKEND", "postgres")
    monkeypatch.setenv("SESSION_REGISTRY_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", pg_migrated)
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        assert client.app.state.pg_session_registry is not None


def test_postgres_visual_memory_records_via_dependency(
    pg_migrated: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.deps import get_visual_memory

    monkeypatch.setenv("VISUAL_MEMORY_BACKEND", "postgres")
    monkeypatch.setenv("SESSION_REGISTRY_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", pg_migrated)
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        created = client.post(
            "/api/v1/sessions", json={"consent": {"policy_version": "p", "camera": True}}
        )
        assert created.status_code == 201, created.text
        sid = created.json()["session"]["session_id"]
        memory = get_visual_memory()
        ev = FrameEvidence(
            frame_id=uuid4(),
            session_id=UUID(sid),
            captured_at=NOW,
            detections=[ObjectDetection(label="door", confidence=0.9, bbox=BOX)],
            clip_embedding=[1.0] + [0.0] * 511,
            provenance=EvidenceProvenance(
                pipeline_version="vision-pipeline/0.3",
                processed_width=64,
                processed_height=64,
                detection=AnalysisRun(provider="fake", model_version="v1", status="ok"),
                ocr=AnalysisRun(provider="none", status="unavailable"),
                embedding=AnalysisRun(provider="openclip", model_version="test", status="ok"),
            ),
        )
        consent = ConsentRecord(policy_version="p", camera=True, recorded_at=NOW)
        assert memory.record(
            ev, consent=consent, session_active=True, retention=timedelta(hours=1), now=NOW
        )
        hits = memory.search_similar(UUID(sid), ev.clip_embedding or [], limit=3)
        assert hits and hits[0].frame_id == ev.frame_id
