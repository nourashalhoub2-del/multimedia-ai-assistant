"""PostgreSQL clip_embedding persistence and cosine retrieval."""

from __future__ import annotations

import json
import math
from contextlib import closing
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app import main
from app.api.deps import get_memory_store, get_question_service, get_session_registry
from app.config import Settings, get_settings
from app.db.psycopg_adapter import connect_sql
from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection
from app.schemas.questions import QuestionCreate
from app.schemas.sessions import ConsentInput, ConsentRecord
from app.services.memory.visual_memory import PostgresVisualMemory
from app.services.questions.question_service import QuestionService
from app.services.sessions.postgres_registry import PostgresSessionRegistry
from app.services.storage.memory_store import MemoryStore
from app.services.vision.embeddings.validation import validate_embedding_vector
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from tests.integration.postgresql.conftest import insert_assistant_session

NOW = datetime(2026, 11, 11, 12, 0, tzinfo=timezone.utc)

BOX = BoundingBox(x_min=0.1, y_min=0.1, x_max=0.4, y_max=0.4)
CONSENT = ConsentRecord(policy_version="t", camera=True, recorded_at=NOW)
RETENTION = timedelta(hours=1)


def _evidence(session_id, vector: list[float]) -> FrameEvidence:
    return FrameEvidence(
        frame_id=uuid4(),
        session_id=session_id,
        captured_at=NOW,
        detections=[ObjectDetection(label="chair", confidence=0.9, bbox=BOX)],
        clip_embedding=vector,
        provenance=EvidenceProvenance(
            pipeline_version="vision-pipeline/0.3",
            processed_width=64,
            processed_height=64,
            detection=AnalysisRun(provider="fake", model_version="v1", status="ok"),
            ocr=AnalysisRun(provider="none", status="unavailable"),
            embedding=AnalysisRun(provider="openclip", model_version="test", status="ok"),
        ),
    )


def test_clip_embedding_persisted_and_similarity_is_session_scoped(pg_conn, pg_sql) -> None:
    sid_a, sid_b = uuid4(), uuid4()
    insert_assistant_session(pg_conn, sid_a)
    insert_assistant_session(pg_conn, sid_b)
    pg_conn.commit()
    memory = PostgresVisualMemory(pg_sql, clock=lambda: NOW)
    anchor = validate_embedding_vector([1.0] + [0.0] * 511, dimensions=512)
    near = validate_embedding_vector([0.99] + [0.01] + [0.0] * 510, dimensions=512)
    ev_anchor = _evidence(sid_a, anchor)
    ev_near = _evidence(sid_a, near)
    ev_other_session = _evidence(sid_b, anchor)
    assert memory.record(ev_anchor, consent=CONSENT, session_active=True, retention=RETENTION, now=NOW)
    assert memory.record(ev_near, consent=CONSENT, session_active=True, retention=RETENTION, now=NOW)
    assert memory.record(ev_other_session, consent=CONSENT, session_active=True, retention=RETENTION, now=NOW)

    hits_a = memory.search_similar(sid_a, anchor, limit=5)
    assert len(hits_a) >= 2
    assert hits_a[0].frame_id == ev_anchor.frame_id
    assert hits_a[0].distance < hits_a[-1].distance

    hits_b = memory.search_similar(sid_b, anchor, limit=5)
    assert len(hits_b) == 1
    assert hits_b[0].frame_id == ev_other_session.frame_id


@pytest.mark.postgresql
def test_real_openclip_checkpoint_produces_stored_vector(request: pytest.FixtureRequest) -> None:
    import os
    from pathlib import Path

    path = os.environ.get("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT", "").strip()
    if not path:
        pytest.skip("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT not set")
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file() and not (resolved / "open_clip_pytorch_model.bin").is_file():
        pytest.skip("checkpoint path missing")
    pytest.importorskip("torch")
    pytest.importorskip("open_clip")

    from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider

    # Use a pre-migrated test database. The pg_conn fixture commits a truncate.
    database_url = request.getfixturevalue("pg_available")
    provider = OpenClipEmbeddingProvider(str(resolved), device="cpu")
    rgb = bytes([128, 64, 32] * (32 * 32))
    vector = provider.embed_rgb(rgb, 32, 32)
    assert len(vector) == 512
    assert all(isinstance(value, (int, float)) and math.isfinite(value) for value in vector)
    assert math.hypot(*vector) == pytest.approx(1.0, abs=1e-5)

    consent = ConsentInput(policy_version="t", camera=True)
    pg_sql, pg_conn = connect_sql(database_url)
    with closing(pg_conn), pg_conn.transaction(force_rollback=True):
        registry = PostgresSessionRegistry(
            pg_sql,
            pg_conn,
            session_ttl_seconds=3600,
            viewer_grant_ttl_seconds=600,
            max_viewer_grants=2,
            metadata_retention_seconds=3600,
            clock=lambda: NOW,
        )
        memory = PostgresVisualMemory(pg_sql, clock=lambda: NOW)
        session, _ = registry.create_session(consent)
        other_session, _ = registry.create_session(consent)
        evidence = FrameEvidence(
            frame_id=uuid4(),
            session_id=session.session_id,
            captured_at=NOW,
            clip_embedding=vector,
            provenance=EvidenceProvenance(
                pipeline_version="vision-pipeline/0.3",
                processed_width=32,
                processed_height=32,
                detection=AnalysisRun(provider="none", status="unavailable"),
                ocr=AnalysisRun(provider="none", status="unavailable"),
                embedding=AnalysisRun(
                    provider=provider.name, model_version=provider.model_version, status="ok"
                ),
            ),
        )
        assert memory.record(
            evidence, consent=session.consent, session_active=session.status == "active",
            retention=RETENTION, now=NOW,
        )

        hit, = memory.search_similar(session.session_id, vector)
        assert hit.frame_id == evidence.frame_id
        assert hit.captured_at == evidence.captured_at
        assert hit.distance == pytest.approx(0.0, abs=1e-6)
        assert hit.embedding_provider == provider.name
        assert hit.embedding_model_version == provider.model_version
        observation, = memory.fetch_observations(session.session_id, [hit.frame_id])
        assert observation.frame_id == evidence.frame_id
        assert observation.session_id == session.session_id

        # The store's read methods expose references and distances, so read the
        # column separately to compare every stored component at float32 precision.
        (stored_vector,), = pg_sql.execute(
            "SELECT clip_embedding::text FROM visual_observations "
            "WHERE session_id = %s AND observation_id = %s",
            (session.session_id, hit.frame_id),
        )
        assert json.loads(stored_vector) == pytest.approx(vector, rel=1e-6, abs=1e-8)
        assert memory.search_similar(other_session.session_id, vector) == []
        assert memory.fetch_observations(other_session.session_id, [hit.frame_id]) == []


@pytest.fixture
def real_openclip_postgres(request: pytest.FixtureRequest):
    import os
    from pathlib import Path

    path = os.environ.get("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT", "").strip()
    if not path:
        pytest.skip("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT not set")
    resolved = Path(path).expanduser().resolve()
    if not resolved.is_file() and not (resolved / "open_clip_pytorch_model.bin").is_file():
        pytest.skip("checkpoint path missing")
    pytest.importorskip("torch")
    pytest.importorskip("open_clip")
    pytest.importorskip("PIL")

    from psycopg import ProgrammingError
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider

    database_url = request.getfixturevalue("pg_available")
    try:
        target = conninfo_to_dict(database_url)
    except (ValueError, ProgrammingError):
        pytest.fail("TEST_DATABASE_URL is invalid", pytrace=False)
    if (target.get("host"), target.get("port"), target.get("dbname")) != (
        "127.0.0.1", "5433", "viewsense_test"
    ) or target.get("hostaddr", "127.0.0.1") != "127.0.0.1":
        pytest.fail("Expected the disposable viewsense_test database on 127.0.0.1:5433", pytrace=False)

    provider = OpenClipEmbeddingProvider(str(resolved), device="cpu")
    return provider, make_conninfo(database_url, hostaddr="127.0.0.1")


def _t06_images():
    from PIL import Image, ImageDraw

    size = (224, 224)
    sign = Image.new("RGB", size, "#202830")
    draw = ImageDraw.Draw(sign)
    draw.rectangle((16, 56, 207, 167), fill="darkgreen", outline="white", width=4)
    draw.text((112, 112), "EXIT", fill="white", font_size=60, anchor="mm")

    checkerboard = Image.new("RGB", size, "black")
    draw = ImageDraw.Draw(checkerboard)
    for y in range(0, size[1], 28):
        for x in range(0, size[0], 28):
            if (x // 28 + y // 28) % 2 == 0:
                draw.rectangle((x, y, x + 27, y + 27), fill="white")

    geometry = Image.new("RGB", size, "gold")
    draw = ImageDraw.Draw(geometry)
    draw.ellipse((14, 18, 122, 126), fill="navy")
    draw.polygon([(138, 64), (206, 193), (48, 193)], fill="crimson")
    return sign, checkerboard, geometry


@pytest.mark.postgresql
def test_real_openclip_text_sign_retrieves_exit_frame(real_openclip_postgres) -> None:
    """T06: the exact text query 'sign' ranks the session's EXIT image first."""
    provider, database_url = real_openclip_postgres
    sign, checkerboard, geometry = _t06_images()
    try:
        query = provider.embed_text("sign")
        exit_vector, checker_vector, geometry_vector = (
            provider.embed_rgb(image.tobytes(), *image.size)
            for image in (sign, checkerboard, geometry)
        )
    finally:
        provider.close()
    for vector in (query, exit_vector, checker_vector, geometry_vector):
        assert len(vector) == 512 and all(map(math.isfinite, vector))
        assert math.hypot(*vector) == pytest.approx(1.0, abs=1e-5)

    provenance = EvidenceProvenance(
        pipeline_version="vision-pipeline/0.3",
        processed_width=sign.width,
        processed_height=sign.height,
        detection=AnalysisRun(provider="none", status="unavailable"),
        ocr=AnalysisRun(provider="none", status="unavailable"),
        embedding=AnalysisRun(provider=provider.name, model_version=provider.model_version, status="ok"),
    )
    pg_sql, pg_conn = connect_sql(database_url)
    with closing(pg_conn), pg_conn.transaction(force_rollback=True):
        assert pg_sql.execute("SELECT current_database()") == [("viewsense_test",)]
        registry = PostgresSessionRegistry(
            pg_sql, pg_conn, session_ttl_seconds=3600, viewer_grant_ttl_seconds=600,
            max_viewer_grants=2, metadata_retention_seconds=3600, clock=lambda: NOW,
        )
        consent = ConsentInput(policy_version="t", camera=True)
        session, _ = registry.create_session(consent)
        other_session, _ = registry.create_session(consent)
        memory = PostgresVisualMemory(pg_sql, clock=lambda: NOW)

        def store_image(owner, vector, captured_at):
            evidence = FrameEvidence(
                frame_id=uuid4(), session_id=owner.session_id, captured_at=captured_at,
                clip_embedding=vector, provenance=provenance,
            )
            assert memory.record(
                evidence, consent=owner.consent, session_active=owner.status == "active",
                retention=RETENTION, now=NOW,
            )
            return evidence.frame_id

        # A recency sort would return a distractor. Store an identical match in another session.
        exit_id = store_image(session, exit_vector, NOW - timedelta(seconds=2))
        checker_id = store_image(session, checker_vector, NOW - timedelta(seconds=1))
        geometry_id = store_image(session, geometry_vector, NOW)
        foreign_id = store_image(other_session, exit_vector, NOW)

        top = memory.search_similar(session.session_id, query, limit=1)
        returned_ids = [hit.frame_id for hit in top]
        print(f"T06 expected EXIT frame_id={exit_id}, returned frame_ids={returned_ids}")
        assert returned_ids == [exit_id]

        hits = memory.search_similar(session.session_id, query)
        assert {hit.frame_id for hit in hits} == {exit_id, checker_id, geometry_id}
        assert all(top[0].distance < hit.distance for hit in hits if hit.frame_id != exit_id)
        assert [hit.frame_id for hit in memory.search_similar(other_session.session_id, query)] == [foreign_id]


@pytest.mark.postgresql
def test_real_openclip_ranks_multiple_images_within_session(real_openclip_postgres) -> None:
    from PIL import Image, ImageDraw

    provider, database_url = real_openclip_postgres
    size = 128
    background = "#202830"
    sign = Image.new("RGB", (size, size), background)
    draw = ImageDraw.Draw(sign)
    draw.rectangle((20, 40, 108, 88), fill="darkgreen", outline="white", width=3)
    draw.text((42, 57), "EXIT", fill="white")
    shifted_sign = Image.new("RGB", sign.size, background)
    shifted_sign.paste(sign, (8, -6))

    checkerboard = Image.new("RGB", sign.size, "black")
    draw = ImageDraw.Draw(checkerboard)
    for y in range(0, size, 16):
        for x in range(0, size, 16):
            if (x // 16 + y // 16) % 2 == 0:
                draw.rectangle((x, y, x + 15, y + 15), fill="white")

    geometry = Image.new("RGB", sign.size, "gold")
    draw = ImageDraw.Draw(geometry)
    draw.ellipse((8, 10, 71, 73), fill="navy")
    draw.polygon([(78, 36), (118, 111), (28, 111)], fill="crimson")

    try:
        vectors = [
            provider.embed_rgb(image.tobytes(), *image.size)
            for image in (sign, shifted_sign, checkerboard, geometry)
        ]
    finally:
        provider.close()
    for vector in vectors:
        assert len(vector) == 512 and all(map(math.isfinite, vector))
        assert math.hypot(*vector) == pytest.approx(1.0, abs=1e-5)

    query, *candidates = vectors
    reference = [
        1.0 - math.fsum(q * x for q, x in zip(query, candidate, strict=True))
        / (math.hypot(*query) * math.hypot(*candidate))
        for candidate in candidates
    ]
    ordered_distances = sorted(reference)
    tolerance = 1e-6
    assert ordered_distances[-1] - ordered_distances[0] > 2 * tolerance

    consent = ConsentInput(policy_version="t", camera=True)
    provenance = EvidenceProvenance(
        pipeline_version="vision-pipeline/0.3",
        processed_width=size,
        processed_height=size,
        detection=AnalysisRun(provider="none", status="unavailable"),
        ocr=AnalysisRun(provider="none", status="unavailable"),
        embedding=AnalysisRun(provider=provider.name, model_version=provider.model_version, status="ok"),
    )
    pg_sql, pg_conn = connect_sql(database_url)
    with closing(pg_conn), pg_conn.transaction(force_rollback=True):
        assert pg_sql.execute("SELECT current_database()") == [("viewsense_test",)]
        registry = PostgresSessionRegistry(
            pg_sql, pg_conn, session_ttl_seconds=3600, viewer_grant_ttl_seconds=600,
            max_viewer_grants=2, metadata_retention_seconds=3600, clock=lambda: NOW,
        )
        memory = PostgresVisualMemory(pg_sql, clock=lambda: NOW)
        session_a, _ = registry.create_session(consent)
        session_b, _ = registry.create_session(consent)

        # Give the closest candidate the oldest timestamp so recency cannot pass.
        candidate_ids = {}
        for rank, index in enumerate(sorted(range(len(candidates)), key=reference.__getitem__)):
            evidence = FrameEvidence(
                frame_id=uuid4(), session_id=session_a.session_id,
                captured_at=NOW - timedelta(seconds=len(candidates) - rank),
                clip_embedding=candidates[index], provenance=provenance,
            )
            assert memory.record(
                evidence, consent=session_a.consent, session_active=session_a.status == "active",
                retention=RETENTION, now=NOW,
            )
            candidate_ids[evidence.frame_id] = reference[index]

        foreign = FrameEvidence(
            frame_id=uuid4(), session_id=session_b.session_id, captured_at=NOW,
            clip_embedding=query, provenance=provenance,
        )
        assert memory.record(
            foreign, consent=session_b.consent, session_active=session_b.status == "active",
            retention=RETENTION, now=NOW,
        )

        hits = memory.search_similar(session_a.session_id, query)
        assert len(hits) == len(candidate_ids)
        assert {hit.frame_id for hit in hits} == candidate_ids.keys()
        distances = [hit.distance for hit in hits]
        assert all(map(math.isfinite, distances))
        assert distances == sorted(distances)
        for hit in hits:
            assert hit.distance == pytest.approx(candidate_ids[hit.frame_id], rel=0, abs=tolerance)
        assert hits[0].captured_at < hits[-1].captured_at

        top = memory.search_similar(session_a.session_id, query, limit=2)
        assert len({hit.frame_id for hit in top}) == len(top) == 2
        assert [hit.distance for hit in top] == pytest.approx(ordered_distances[:2], rel=0, abs=tolerance)
        for hit in top:
            assert hit.distance == pytest.approx(candidate_ids[hit.frame_id], rel=0, abs=tolerance)
        if ordered_distances[2] - ordered_distances[1] > 2 * tolerance:
            assert {hit.frame_id for hit in top} == {hit.frame_id for hit in hits[:2]}

        newest = max(hits, key=lambda hit: hit.captured_at)
        assert newest.distance > hits[0].distance
        bounded, = memory.search_similar(
            session_a.session_id, query, since=newest.captured_at, until=NOW, limit=1,
        )
        assert bounded.frame_id == newest.frame_id
        assert bounded.distance == pytest.approx(candidate_ids[newest.frame_id], rel=0, abs=tolerance)

        assert memory.fetch_observations(session_a.session_id, [foreign.frame_id]) == []
        own_hit, = memory.search_similar(session_b.session_id, query)
        assert own_hit.frame_id == foreign.frame_id
        assert own_hit.distance == pytest.approx(0.0, abs=tolerance)


def _historical_sign_images():
    from PIL import Image, ImageDraw

    size = 128
    background = "#202830"
    current_image = Image.new("RGB", (size, size), background)
    draw = ImageDraw.Draw(current_image)
    draw.rectangle((20, 40, 108, 88), fill="darkgreen", outline="white", width=3)
    draw.text((42, 57), "EXIT", fill="white")
    earlier_image = Image.new("RGB", current_image.size, background)
    earlier_image.paste(current_image, (8, -6))
    return current_image, earlier_image


@pytest.mark.postgresql
def test_real_historical_question_uses_eligible_frame(real_openclip_postgres) -> None:
    from PIL import Image, ImageDraw

    provider, database_url = real_openclip_postgres
    current_image, earlier_image = _historical_sign_images()
    size = current_image.width
    other_image = Image.new("RGB", current_image.size, "gold")
    ImageDraw.Draw(other_image).ellipse((20, 20, 108, 108), fill="navy")

    try:
        query, earlier_vector, other_vector = (
            provider.embed_rgb(image.tobytes(), *image.size)
            for image in (current_image, earlier_image, other_image)
        )
    finally:
        provider.close()
    for vector in (query, earlier_vector, other_vector):
        assert len(vector) == 512 and all(map(math.isfinite, vector))
    similarity = math.fsum(a * b for a, b in zip(query, earlier_vector, strict=True)) / (
        math.hypot(*query) * math.hypot(*earlier_vector)
    )
    # The exact query copies are closer, and the shifted sign clears the citation threshold.
    assert 0.0 < similarity < 1.0 - 1e-6
    expected_score = (1.0 + similarity) / 2.0

    provenance = EvidenceProvenance(
        pipeline_version="vision-pipeline/0.3",
        processed_width=size,
        processed_height=size,
        detection=AnalysisRun(provider="none", status="unavailable"),
        ocr=AnalysisRun(provider="none", status="unavailable"),
        embedding=AnalysisRun(provider=provider.name, model_version=provider.model_version, status="ok"),
    )
    pg_sql, pg_conn = connect_sql(database_url)
    with closing(pg_conn), pg_conn.transaction(force_rollback=True):
        assert pg_sql.execute("SELECT current_database()") == [("viewsense_test",)]
        registry = PostgresSessionRegistry(
            pg_sql, pg_conn, session_ttl_seconds=3600, viewer_grant_ttl_seconds=600,
            max_viewer_grants=2, metadata_retention_seconds=3600, clock=lambda: NOW - timedelta(minutes=10),
        )
        consent = ConsentInput(policy_version="t", camera=True)
        session, _ = registry.create_session(consent)
        other_session, _ = registry.create_session(consent)
        memory = PostgresVisualMemory(pg_sql, clock=lambda: NOW)

        def store_observation(owner, vector, minutes_ago):
            frame = FrameEvidence(
                frame_id=uuid4(), session_id=owner.session_id, captured_at=NOW - timedelta(minutes=minutes_ago),
                clip_embedding=vector, provenance=provenance,
            )
            assert memory.record(
                frame, consent=owner.consent, session_active=owner.status == "active", retention=RETENTION, now=NOW,
            )
            return frame

        current = store_observation(session, query, 0)
        eligible = store_observation(session, earlier_vector, 5)
        outside = store_observation(session, query, 6)
        foreign_match = store_observation(other_session, query, 2)
        foreign_other = store_observation(other_session, other_vector, 3)

        # Only the current frame is cached. The historical citation must come from PostgreSQL.
        recent = MemoryStore()
        recent.add_frame(current)
        service = QuestionService(
            store=recent, vlm=GroundedTemplateProvider(clock=lambda: NOW),
            settings=Settings(_env_file=None, vlm_provider="grounded"), visual_memory=memory, clock=lambda: NOW,
        )
        response = service.answer_question(QuestionCreate(
            session_id=session.session_id,
            question_text="Did I see something similar in the last five minutes?",
            language="en",
        ))

        assert response.uncertainty.reason_code == "semantic_similarity"
        citations = {ref.frame_id: ref for ref in response.evidence_refs}
        assert set(citations) == {current.frame_id, eligible.frame_id}
        assert citations[current.frame_id].relevance_score is None
        assert citations[eligible.frame_id].captured_at == eligible.captured_at
        assert citations[eligible.frame_id].relevance_score == pytest.approx(expected_score, abs=1e-6)

        hits = memory.search_similar(session.session_id, query, since=NOW - timedelta(minutes=5), until=NOW)
        assert [hit.frame_id for hit in hits] == [eligible.frame_id]
        assert {outside.frame_id, foreign_match.frame_id, foreign_other.frame_id}.isdisjoint(citations)


@pytest.mark.postgresql
def test_real_historical_question_http_cites_eligible_frame(real_openclip_postgres, fake_clock, monkeypatch) -> None:
    """T12: an authenticated delayed POST cites the in-window real pgvector match."""
    provider, database_url = real_openclip_postgres
    current_image, earlier_image = _historical_sign_images()
    try:
        anchor_vector, eligible_vector = (
            provider.embed_rgb(image.tobytes(), *image.size) for image in (current_image, earlier_image)
        )
    finally:
        provider.close()
    cosine = math.fsum(a * b for a, b in zip(anchor_vector, eligible_vector, strict=True)) / (
        math.hypot(*anchor_vector) * math.hypot(*eligible_vector)
    )
    # The out-of-window frame uses the exact anchor image, so it would rank higher.
    assert 0.0 < cosine < 1.0 - 1e-6
    expected_score = (1.0 + cosine) / 2.0
    provenance = EvidenceProvenance(
        pipeline_version="vision-pipeline/0.3",
        processed_width=current_image.width,
        processed_height=current_image.height,
        detection=AnalysisRun(provider="none", status="unavailable"),
        ocr=AnalysisRun(provider="none", status="unavailable"),
        embedding=AnalysisRun(provider=provider.name, model_version=provider.model_version, status="ok"),
    )

    # Keep lifespan on local memory backends. Only the injected registry and
    # visual memory use SQL, and they share the caller-owned rollback transaction.
    settings = Settings(
        _env_file=None, APP_ENV="test", SESSION_AUTH_MODE="enforced", DATABASE_URL="",
        SESSION_REGISTRY_BACKEND="memory", SESSION_STORE_BACKEND="memory", VISUAL_MEMORY_BACKEND="memory",
        SESSION_CLEANUP_ENABLED=False, VLM_PROVIDER="grounded", MEDIA_STREAMING_ENABLED=False,
        LIVEKIT_ROOM_CONTROL="none", LIVEKIT_FRAME_SAMPLER_ENABLED=False, FRAME_INGESTION_ENABLED=False,
        INTERNAL_FRAME_PROCESS_ENABLED=False, VOICE_QUESTIONS_ENABLED=False,
    )
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    app = main.create_app()
    fake_clock.now = NOW - timedelta(minutes=10)

    pg_sql, pg_conn = connect_sql(database_url)
    with closing(pg_conn), pg_conn.transaction(force_rollback=True):
        assert pg_sql.execute("SELECT current_database()") == [("viewsense_test",)]
        registry = PostgresSessionRegistry(
            pg_sql, pg_conn, session_ttl_seconds=3600, viewer_grant_ttl_seconds=600,
            max_viewer_grants=2, metadata_retention_seconds=3600, clock=fake_clock,
        )
        memory = PostgresVisualMemory(pg_sql, clock=lambda: NOW)

        def question_service() -> QuestionService:
            return QuestionService(
                store=get_memory_store(), vlm=GroundedTemplateProvider(clock=fake_clock),
                settings=settings, visual_memory=memory, clock=fake_clock,
            )

        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_session_registry] = lambda: registry
        app.dependency_overrides[get_question_service] = question_service
        with TestClient(app) as client:
            created = client.post("/api/v1/sessions", json={"consent": {"policy_version": "t", "camera": True}})
            assert created.status_code == 201, created.text
            body = created.json()
            session_id = body["session"]["session_id"]
            session = registry.get_session(UUID(session_id))

            def record_frame(vector: list[float], minutes_before_post: int) -> FrameEvidence:
                frame = FrameEvidence(
                    frame_id=uuid4(), session_id=session.session_id,
                    captured_at=NOW - timedelta(minutes=minutes_before_post),
                    clip_embedding=vector, provenance=provenance,
                )
                assert memory.record(
                    frame, consent=session.consent, session_active=session.status == "active",
                    retention=RETENTION, now=NOW,
                )
                return frame

            outside = record_frame(anchor_vector, 6)
            eligible = record_frame(eligible_vector, 5)
            current = record_frame(anchor_vector, 0)
            get_memory_store().add_frame(current)
            fake_clock.advance(10 * 60)
            response = client.post(
                "/api/v1/questions",
                headers={"Authorization": f"Bearer {body['credential']['access_token']}"},
                json={
                    "session_id": session_id,
                    "language": "en",
                    "question_text": "Did I see something similar in the last five minutes?",
                },
            )
            assert response.status_code == 200, response.text
            answer = response.json()
            assert answer["uncertainty"]["reason_code"] == "semantic_similarity"
            refs = {ref["frame_id"]: ref for ref in answer["evidence_refs"]}
            scored = {
                frame_id: ref["relevance_score"]
                for frame_id, ref in refs.items()
                if ref.get("relevance_score") is not None
            }
            assert str(outside.frame_id) not in scored
            assert scored == {str(eligible.frame_id): pytest.approx(expected_score, rel=0, abs=1e-6)}
            assert refs[str(current.frame_id)].get("relevance_score") is None
