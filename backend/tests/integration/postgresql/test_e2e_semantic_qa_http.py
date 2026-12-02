"""HTTP end-to-end: frame ingest → Postgres visual memory → semantic Q&A (Task 40/24).

Uses a **test-only** axis embedder injected via dependency override. It is not a
production provider and never ships as default inference.
"""

from __future__ import annotations

import io
import math
from collections.abc import Generator
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from app.api.deps import (
    get_frame_ingestion,
    get_frame_ingestion_optional,
    get_memory_store,
    get_session_registry,
    get_visual_memory,
    init_frame_ingestion,
)
from app.config import get_settings
from app.main import create_app
from app.services.vision.decoder import PillowDecoder, frame_quality
from app.services.vision.image_validation import ImageLimits
from app.services.vision.ingestion import FrameIngestionService
from app.services.vision.pipeline import VisionPipeline
from app.services.vision.providers import RawDetection
pytestmark = pytest.mark.postgresql


@dataclass
class _EmbeddingSignal:
    primary: int = 0
    secondary: int = 1
    w_primary: float = 1.0
    w_secondary: float = 0.0


class _AxisTestEmbedder:
    """Test-only embedder: deterministic 512-d unit vectors (never used in production)."""

    name = "test-axis-embedder"
    dimensions = 512
    model_version = "test-only/v1"

    def __init__(self) -> None:
        self.signal = _EmbeddingSignal()

    def embed_rgb(self, rgb: bytes, width: int, height: int) -> list[float]:
        vec = [0.0] * 512
        vec[self.signal.primary % 512] = self.signal.w_primary
        if self.signal.w_secondary > 0:
            vec[self.signal.secondary % 512] = self.signal.w_secondary
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


class _ScriptedDetector:
    name, model_version, labels = "scripted-e2e", "v1", frozenset({"object"})

    def detect(self, image):
        return [RawDetection("object", 0.88, (0.1, 0.1, 0.5, 0.5))]


class _Mono:
    t = 1000.0

    def __call__(self) -> float:
        return self.t


class _Rt:
    def __init__(self, pipeline: VisionPipeline, embedder: _AxisTestEmbedder) -> None:
        self._pipeline = pipeline
        self.embedder = embedder

    def pipeline(self) -> VisionPipeline:
        return self._pipeline

    def status(self) -> dict:
        return {}


@pytest.fixture
def pg_e2e_client(
    pg_migrated: str,
    fake_clock,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[dict, None, None]:
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("FRAME_INGESTION_ENABLED", "true")
    monkeypatch.setenv("VLM_PROVIDER", "grounded")
    monkeypatch.setenv("VISUAL_MEMORY_BACKEND", "postgres")
    monkeypatch.setenv("SESSION_REGISTRY_BACKEND", "postgres")
    monkeypatch.setenv("DATABASE_URL", pg_migrated)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "none")
    monkeypatch.setenv("FRAME_MIN_INTERVAL_MS", "100")
    monkeypatch.setenv("FRAME_RATE_LIMIT_PER_MINUTE", "600")
    get_settings.cache_clear()
    app = create_app()
    embedder = _AxisTestEmbedder()
    mono = _Mono()
    pipeline = VisionPipeline(
        detector=_ScriptedDetector(),
        decoder=PillowDecoder(),
        clock=fake_clock,
        quality_fn=frame_quality,
        limits=ImageLimits(max_age=timedelta(seconds=60)),
        embedder=embedder,
    )
    runtime = _Rt(pipeline, embedder)

    with TestClient(app) as client:
        registry = get_session_registry()
        store = get_memory_store()
        memory = get_visual_memory()
        ingestion = FrameIngestionService(
            registry=registry,
            store=store,
            visual_memory=memory,
            runtime=runtime,
            min_interval_ms=100,
            rate_limit_per_minute=600,
            max_concurrent=2,
            retention=timedelta(hours=2),
            clock=fake_clock,
            monotonic=mono,
            embedding_duplicate_max_distance=0.06,
        )
        init_frame_ingestion(ingestion)
        client.app.dependency_overrides[get_frame_ingestion] = lambda: ingestion
        client.app.dependency_overrides[get_frame_ingestion_optional] = lambda: ingestion
        yield {
            "client": client,
            "clock": fake_clock,
            "mono": mono,
            "embedder": embedder,
            "memory": memory,
        }
    get_settings.cache_clear()


def _png(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, "PNG")
    return buf.getvalue()


def _start(world: dict) -> tuple[str, str]:
    client: TestClient = world["client"]
    r = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True}})
    assert r.status_code == 201, r.text
    body = r.json()
    return body["session"]["session_id"], body["credential"]["access_token"]


def _upload(world, token: str, sid: str, color: tuple[int, int, int], *, signal: _EmbeddingSignal | None = None) -> dict:
    world["mono"].t += 0.2
    world["clock"].advance(0.2)
    if signal is not None:
        world["embedder"].signal = signal
    else:
        world["embedder"].signal = _EmbeddingSignal(primary=color[0] % 32, secondary=color[1] % 32)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "image/png",
        "X-Captured-At": world["clock"].now.isoformat(),
    }
    r = world["client"].post(f"/api/v1/sessions/{sid}/frames", content=_png(color), headers=headers)
    return r


def _ask(client: TestClient, token: str, sid: str, question: str) -> dict:
    r = client.post(
        "/api/v1/questions",
        headers={"Authorization": f"Bearer {token}"},
        json={"session_id": sid, "question_text": question, "language": "en"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_e2e_frame_persisted_in_postgres_and_similar_question_cites_evidence(pg_e2e_client) -> None:
    w = pg_e2e_client
    client = w["client"]
    sid_a, token_a = _start(w)
    # Distinct enough for dedup (>0.06 cosine distance) but still semantically close.
    earlier_signal = _EmbeddingSignal(primary=0, w_primary=1.0)
    current_signal = _EmbeddingSignal(primary=0, w_primary=0.92, w_secondary=0.38, secondary=1)

    # Earlier sighting (becomes historical once we upload the current view).
    earlier = _upload(w, token_a, sid_a, (10, 20, 30), signal=earlier_signal)
    assert earlier.status_code == 200 and earlier.json()["stored"] is True
    earlier_id = earlier.json()["frame_id"]

    # Current camera view (semantic anchor = most recent embedding).
    current = _upload(w, token_a, sid_a, (12, 22, 32), signal=current_signal)
    assert current.status_code == 200 and current.json()["stored"] is True

    obs = client.get(
        f"/api/v1/sessions/{sid_a}/observations",
        params={"limit": 20},
        headers={"Authorization": f"Bearer {token_a}"},
    )
    assert obs.status_code == 200
    obs_ids = {o["observation_id"] for o in obs.json()["observations"]}
    assert {earlier_id, current.json()["frame_id"]}.issubset(obs_ids)

    answer = _ask(client, token_a, sid_a, "Did an earlier view look similar to this one?")
    cited = {ref["frame_id"] for ref in answer["evidence_refs"]}
    assert earlier_id in cited
    assert any(ref.get("relevance_score") is not None and ref["relevance_score"] >= 0.5 for ref in answer["evidence_refs"])
    assert answer["uncertainty"]["reason_code"] in ("semantic_similarity", "no_similar_history", None)


def test_e2e_other_session_cannot_see_similar_evidence(pg_e2e_client) -> None:
    w = pg_e2e_client
    client = w["client"]
    sid_a, token_a = _start(w)
    _upload(w, token_a, sid_a, (5, 5, 5), signal=_EmbeddingSignal(primary=2, w_primary=1.0))
    _upload(w, token_a, sid_a, (6, 6, 6), signal=_EmbeddingSignal(primary=2, w_primary=0.99, w_secondary=0.05, secondary=3))

    sid_b, token_b = _start(w)
    _upload(w, token_b, sid_b, (7, 7, 7), signal=_EmbeddingSignal(primary=2, w_primary=1.0))

    answer_b = _ask(client, token_b, sid_b, "Have you seen something similar before?")
    cited_b = {ref["frame_id"] for ref in answer_b["evidence_refs"]}

    obs_a = client.get(
        f"/api/v1/sessions/{sid_a}/observations",
        headers={"Authorization": f"Bearer {token_a}"},
    ).json()["observations"]
    secret_ids = {o["observation_id"] for o in obs_a}
    assert cited_b.isdisjoint(secret_ids)

    assert (
        client.get(
            f"/api/v1/sessions/{sid_a}/observations",
            headers={"Authorization": f"Bearer {token_b}"},
        ).status_code
        == 403
    )


def test_e2e_near_duplicate_suppresses_storage(pg_e2e_client) -> None:
    w = pg_e2e_client
    client = w["client"]
    sid, token = _start(w)
    sig = _EmbeddingSignal(primary=7, w_primary=1.0)
    first = _upload(w, token, sid, (7, 8, 9), signal=sig)
    assert first.status_code == 200 and first.json()["stored"] is True
    near_sig = _EmbeddingSignal(primary=7, w_primary=0.99, w_secondary=0.08, secondary=8)
    dup = _upload(w, token, sid, (7, 9, 9), signal=near_sig)
    assert dup.status_code == 200
    body = dup.json()
    assert body["status"] == "duplicate"
    assert body["stored"] is False
    assert body["frame_id"] == first.json()["frame_id"]
    assert "near_duplicate" in body["issues"]

    count = len(
        client.get(
            f"/api/v1/sessions/{sid}/observations",
            headers={"Authorization": f"Bearer {token}"},
        ).json()["observations"]
    )
    assert count == 1


def test_e2e_auth_and_validation_failures(pg_e2e_client) -> None:
    w = pg_e2e_client
    client = w["client"]
    sid, token = _start(w)
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/frames",
            content=_png((1, 2, 3)),
            headers={"Content-Type": "image/png", "X-Captured-At": w["clock"].now.isoformat()},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/questions",
            json={"session_id": sid, "question_text": "similar?", "language": "en"},
        ).status_code
        == 401
    )
    other_sid, other_token = _start(w)
    assert (
        client.post(
            f"/api/v1/sessions/{sid}/frames",
            content=_png((2, 3, 4)),
            headers={
                "Authorization": f"Bearer {other_token}",
                "Content-Type": "image/png",
                "X-Captured-At": w["clock"].now.isoformat(),
            },
        ).status_code
        == 403
    )
    empty = client.post(
        f"/api/v1/sessions/{sid}/frames",
        content=b"",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "image/png",
            "X-Captured-At": w["clock"].now.isoformat(),
        },
    )
    assert empty.status_code == 422
    _ = other_sid


def test_e2e_pg_similarity_search_matches_stored_vectors(pg_e2e_client) -> None:
    w = pg_e2e_client
    client = w["client"]
    sid, token = _start(w)
    sig_a = _EmbeddingSignal(primary=15, w_primary=1.0)
    sig_b = _EmbeddingSignal(primary=15, w_primary=0.92, w_secondary=0.38, secondary=16)
    _upload(w, token, sid, (15, 0, 0), signal=sig_a)
    _upload(w, token, sid, (16, 1, 0), signal=sig_b)
    w["embedder"].signal = sig_b
    query = w["embedder"].embed_rgb(b"\x00" * (64 * 48 * 3), 64, 48)
    hits = w["memory"].search_similar(UUID(sid), query, limit=5)
    assert len(hits) >= 2
