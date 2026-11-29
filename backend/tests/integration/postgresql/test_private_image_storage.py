"""Real PG, synthetic pixels, uniquely owned sessions; never truncate/reset data."""
import hashlib
import json
import os
import subprocess
import sys
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_memory_store, get_room_controller, get_session_registry
from app.config import get_settings
from app.db.psycopg_adapter import connect_sql
from app.main import create_app
from app.schemas.evidence import AnalysisRun
from app.schemas.sessions import ConsentInput
from app.services.sessions.postgres_registry import PostgresSessionRegistry
from app.services.storage.private_images import PrivateImageStorage
from app.services.vision.image_anonymizer import LocalImageAnonymizer
from tests.fixtures.evidence import sample_pipeline_evidence
from tests.test_private_image_anonymizer import synthetic_image

pytestmark = pytest.mark.postgresql
TTL = timedelta(seconds=180)


@pytest.fixture
def images_world(pg_migrated, fake_clock, monkeypatch):
    # pg_migrated applies additive migrations only. Do not use pg_conn/pg_sql:
    # their legacy fixture truncates tables, which this phase does not authorize.
    db, conn = connect_sql(pg_migrated)
    conn.autocommit = True
    registry = PostgresSessionRegistry(db, conn, session_ttl_seconds=7200,
        viewer_grant_ttl_seconds=3600, max_viewer_grants=2,
        metadata_retention_seconds=3600, clock=fake_clock)
    session, credential = registry.create_session(ConsentInput(policy_version="phase7d-test", camera=True,
                                                               image_storage=True))
    other, other_credential = registry.create_session(ConsentInput(policy_version="phase7d-test", camera=True))
    memory = registry.build_visual_memory(retention=TTL)
    anonymizer = LocalImageAnonymizer()
    monkeypatch.setattr(anonymizer, "_faces", lambda gray: [(20, 12, 20, 20)])
    images = PrivateImageStorage(lambda: connect_sql(pg_migrated), clock=fake_clock, anonymizer=anonymizer)
    preview = (synthetic_image().tobytes(), 64, 48)

    def seed():
        ev = sample_pipeline_evidence(frame_id=uuid4(), session_id=session.session_id, captured_at=fake_clock())
        ev.clip_embedding = [1.] + [0.] * 511
        ev.provenance.embedding = AnalysisRun(provider="fixture", model_version="test", status="ok")
        assert memory.record(ev, consent=registry.consent_for(session.session_id), session_active=True,
                             retention=TTL, now=fake_clock())
        return ev

    def consent(**updates):
        fake_clock.advance(.001)
        current = registry.get_session(session.session_id).consent.model_dump(exclude={"recorded_at"})
        return registry.update_consent(session.session_id, ConsentInput(**(current | updates)))

    w = SimpleNamespace(db=db, conn=conn, registry=registry, memory=memory, images=images,
        session=session, token=credential.access_token, other=other, other_token=other_credential.access_token,
        seed=seed, consent=consent, clock=fake_clock, preview=preview, url=pg_migrated)
    try:
        yield w
    finally:
        images.close()
        for sid in (session.session_id, other.session_id):
            db.execute("DELETE FROM assistant_sessions WHERE session_id=%s", (sid,))
            db.execute("DELETE FROM retention_audit_events WHERE session_id=%s", (sid,))
        conn.close()


def test_exact_metadata_and_only_anonymized_pixels_persist(images_world):
    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    rows = w.db.execute("SELECT anonymized_jpeg, captured_at, evidence_json, purge_after "
                        "FROM visual_observations WHERE observation_id=%s", (ev.frame_id,))
    jpeg, captured, snapshot, expiry = rows[0]
    assert bytes(jpeg) != w.preview[0] and bytes(jpeg).startswith(b"\xff\xd8")
    assert captured == ev.captured_at and expiry == captured+TTL
    assert snapshot == json.loads(ev.model_dump_json())
    rebuilt = w.memory.fetch_observations(w.session.session_id, [ev.frame_id])[0]
    assert rebuilt.detections == ev.detections and rebuilt.ocr_lines == ev.ocr_lines
    assert rebuilt.clip_embedding == ev.clip_embedding
    assert not w.images.store(ev, w.preview)  # one payload per exact observation
    assert w.images.read(w.other.session_id, ev.frame_id) is None


def test_consent_default_off_revocation_regrant_and_camera_withdrawal(images_world):
    w = images_world
    w.consent(image_storage=False)
    ev = w.seed()
    assert not w.images.store(ev, w.preview)
    w.consent(image_storage=True)
    assert not w.images.store(ev, w.preview)  # no retrospective storage
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    w.consent(image_storage=False)
    assert w.images.read(w.session.session_id, ev.frame_id) is None
    assert w.db.execute("SELECT anonymized_jpeg FROM visual_observations WHERE observation_id=%s",
                        (ev.frame_id,))[0][0] is None
    w.consent(image_storage=True)
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    w.consent(camera=False)
    assert w.images.read(w.session.session_id, ev.frame_id) is None


@pytest.mark.parametrize("action", ["revoke", "revoke_regrant", "delete", "refresh", "end", "expire"])
def test_changes_during_anonymization_cannot_restore_image(images_world, monkeypatch, action):
    w = images_world
    ev = w.seed()
    original = w.images._anonymizer.anonymize

    def interrupted(evidence, preview):
        jpeg = original(evidence, preview)
        if action.startswith("revoke"):
            w.consent(image_storage=False)
            if action == "revoke_regrant":
                w.consent(image_storage=True)
        elif action == "delete":
            w.images.delete(w.session.session_id, ev.frame_id)
        elif action == "refresh":
            w.clock.advance(1)
            changed = ev.model_copy(update={"captured_at": w.clock()})
            assert w.memory.refresh(changed, retention=TTL, now=w.clock())
        elif action == "end":
            w.registry.end_session(w.session.session_id)
        else:
            w.clock.advance(180)
        return jpeg

    monkeypatch.setattr(w.images._anonymizer, "anonymize", interrupted)
    assert not w.images.store(ev, w.preview)
    assert w.images.read(w.session.session_id, ev.frame_id) is None


def test_refresh_never_pairs_old_pixels_with_new_metadata(images_world):
    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    w.clock.advance(1)
    refreshed = ev.model_copy(deep=True)
    refreshed.captured_at = w.clock()
    refreshed.detections[0].label = "book"
    refreshed.ocr_lines = []
    assert w.memory.refresh(refreshed, retention=TTL, now=w.clock())
    assert w.images.read(w.session.session_id, ev.frame_id) is None
    assert not w.images.store(ev, w.preview)
    assert w.images.store(refreshed, w.preview)
    # Same-capture OCR enrichment also invalidates the old snapshot's payload.
    refreshed.ocr_lines = ev.ocr_lines
    assert w.memory.refresh(refreshed, retention=TTL, now=w.clock())
    assert w.images.read(w.session.session_id, ev.frame_id) is None


def test_expiry_boundary_and_automatic_cleanup_without_new_frames(images_world):
    import asyncio
    from app.services.memory.cleanup import VisualMemoryCleanupWorker

    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    w.clock.advance(179.999)
    assert w.images.read(w.session.session_id, ev.frame_id)
    w.clock.advance(.001)
    assert w.images.read(w.session.session_id, ev.frame_id) is None

    async def sweep():
        worker = VisualMemoryCleanupWorker(w.memory, interval_seconds=.01, clock=w.clock, images=w.images)
        worker.start()
        try:
            for _ in range(200):
                if worker.runs:
                    break
                await asyncio.sleep(.01)
            assert worker.runs and not worker.failures
        finally:
            await worker.stop()

    asyncio.run(sweep())
    assert w.db.execute("SELECT observation_id FROM visual_observations WHERE observation_id=%s", (ev.frame_id,)) == []
    assert w.registry.get_session(w.session.session_id).status == "active"


def test_anonymization_failure_and_storage_errors_leave_no_payload(images_world, monkeypatch):
    w = images_world
    ev = w.seed()
    def fail(*args):
        raise RuntimeError("synthetic failure")
    monkeypatch.setattr(w.images._anonymizer, "anonymize", fail)
    assert not w.images.store(ev, w.preview)
    assert w.images.read(w.session.session_id, ev.frame_id) is None
    assert w.memory.fetch_observations(w.session.session_id, [ev.frame_id])
    monkeypatch.setattr(w.images, "_connect", fail)
    assert not w.images.store(ev, w.preview)


def test_owner_authorization_no_public_access_manual_delete_and_end(images_world, monkeypatch):
    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    monkeypatch.setenv("PRIVATE_IMAGE_STORAGE_ENABLED", "true")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_session_registry] = lambda: w.registry
    from app.services.livekit.room_control import NoLiveKitRoomController
    from app.services.storage.memory_store import MemoryStore
    app.dependency_overrides[get_room_controller] = lambda: NoLiveKitRoomController()
    app.dependency_overrides[get_memory_store] = lambda: MemoryStore()
    # No lifespan: use existing isolated DB service, no real models/services.
    app.state.private_images = w.images
    path = f"/api/v1/sessions/{w.session.session_id}/observations/{ev.frame_id}/image"
    owner = {"Authorization": "Bearer " + w.token}
    viewer = w.registry.issue_viewer_credential(w.session.session_id)
    client = TestClient(app)
    try:
        app.state.private_images = w.images
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer "+w.other_token}).status_code == 403
        viewed = client.get(path, headers={"Authorization": "Bearer "+viewer.access_token})
        assert viewed.status_code == 200 and viewed.content == client.get(path, headers=owner).content
        assert viewed.headers["cache-control"] == "no-store, private"
        assert client.delete(path, headers={"Authorization": "Bearer "+viewer.access_token}).status_code == 403
        reply = client.get(path, headers=owner)
        assert reply.status_code == 200 and reply.headers["content-type"] == "image/jpeg"
        assert reply.headers["cache-control"] == "no-store, private"
        consent_path = f"/api/v1/sessions/{w.session.session_id}/consent"
        w.clock.advance(.001)
        response = client.put(consent_path, headers=owner, json={"policy_version": "phase7d-test",
            "camera": True, "image_storage": False})
        assert response.status_code == 200 and not response.json()["consent"]["image_storage"]
        assert client.get(path, headers=owner).status_code == 404
        assert client.get(path, headers={"Authorization": "Bearer "+viewer.access_token}).status_code == 404
        w.consent(image_storage=True)
        ev = w.seed()
        path = f"/api/v1/sessions/{w.session.session_id}/observations/{ev.frame_id}/image"
        assert w.images.store(ev, w.preview)
        assert client.delete(path, headers=owner).status_code == 204
        assert client.get(path, headers=owner).status_code == 404
        assert not w.images.store(ev, w.preview)
        another = w.seed()
        assert w.images.store(another, w.preview)
        w.registry.end_session(w.session.session_id)
        assert client.get(path, headers=owner).status_code == 401
        assert w.db.execute("SELECT count(*) FROM visual_observations WHERE session_id=%s AND anonymized_jpeg IS NOT NULL",
                            (w.session.session_id,))[0][0] == 0
    finally:
        client.close()


@pytest.mark.parametrize("change", ["expire", "delete", "revoke", "disabled"])
def test_viewer_image_reads_remain_session_scoped_and_respect_unavailability(images_world, monkeypatch, change):
    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    monkeypatch.setenv("PRIVATE_IMAGE_STORAGE_ENABLED", "true")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_session_registry] = lambda: w.registry
    app.state.private_images = w.images
    viewer = w.registry.issue_viewer_credential(w.session.session_id)
    foreign = w.registry.issue_viewer_credential(w.other.session_id)
    path = f"/api/v1/sessions/{w.session.session_id}/observations/{ev.frame_id}/image"
    headers = {"Authorization": "Bearer " + viewer.access_token}
    client = TestClient(app)  # no lifespan/model initialization; use isolated service
    try:
        assert client.get(path, headers=headers).status_code == 200
        assert client.get(path, headers={"Authorization": "Bearer " + foreign.access_token}).status_code == 403
        assert client.delete(path, headers=headers).status_code == 403
        if change == "expire":
            w.clock.advance(180)
        elif change == "delete":
            w.images.delete(w.session.session_id, ev.frame_id)
        elif change == "revoke":
            w.consent(image_storage=False)
        else:
            monkeypatch.setenv("PRIVATE_IMAGE_STORAGE_ENABLED", "false")
            get_settings.cache_clear()
        assert client.get(path, headers=headers).status_code == 404
    finally:
        client.close()


def test_image_survives_new_python_process(images_world):
    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    expected = hashlib.sha256(w.images.read(w.session.session_id, ev.frame_id)).hexdigest()
    worker = '''
import hashlib, os, sys
from datetime import datetime
from uuid import UUID
from app.db.psycopg_adapter import connect_sql
from app.services.storage.private_images import PrivateImageStorage
service = PrivateImageStorage(lambda: connect_sql(os.environ['TEST_DATABASE_URL']),
    clock=lambda: datetime.fromisoformat(sys.argv[3]))
try:
    image = service.read(UUID(sys.argv[1]), UUID(sys.argv[2]))
    print(hashlib.sha256(image).hexdigest())
finally:
    service.close()
'''
    result = subprocess.run([sys.executable, "-B", "-c", worker, str(w.session.session_id), str(ev.frame_id),
                             w.clock().isoformat()], env=os.environ.copy(), capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == expected


def test_deleting_observation_or_session_removes_bytes(images_world):
    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    assert w.memory.delete_session(w.session.session_id) == 1
    assert w.images.read(w.session.session_id, ev.frame_id) is None
    assert not w.images.store(ev, w.preview)


def test_image_expiry_is_180_even_with_longer_legacy_metadata(images_world):
    w = images_world
    ev = w.seed()
    assert w.images.store(ev, w.preview)
    w.db.execute("UPDATE visual_observations SET purge_after=%s WHERE observation_id=%s",
                 (w.clock()+timedelta(hours=1), ev.frame_id))
    w.clock.advance(180)
    assert w.images.read(w.session.session_id, ev.frame_id) is None
    assert w.images.purge_expired(w.clock()) == 1
    assert w.db.execute("SELECT anonymized_jpeg FROM visual_observations WHERE observation_id=%s",
                         (ev.frame_id,))[0][0] is None


@pytest.mark.parametrize("case", ["dark_pixels", "empty_pixels", "image_too_dark", "image_blurry", "no_evidence"])
def test_unusable_captures_have_metadata_but_no_postgresql_jpeg(images_world, case):
    w = images_world
    ev = w.seed()
    preview = w.preview
    if case.endswith("pixels"):
        preview = (bytes([0 if case == "dark_pixels" else 128]) * (64*48*3), 64, 48)
    elif case == "no_evidence":
        ev.detections, ev.ocr_lines = [], []
    else:
        ev.provenance.quality_issues = [case]
    assert w.memory.refresh(ev, retention=TTL, now=w.clock())
    assert not w.images.store(ev, preview)
    assert w.db.execute("SELECT anonymized_jpeg FROM visual_observations WHERE observation_id=%s", (ev.frame_id,))[0][0] is None
    assert w.memory.fetch_observations(w.session.session_id, [ev.frame_id])[0] == ev


def test_capture_bound_reads_and_stored_image_filter_pagination(images_world):
    from app.services.memory.query import ObservationQuery
    w = images_world
    captures = [w.seed() for _ in range(5)]
    for ev in captures[::2]:
        assert w.images.store(ev, w.preview)
    expected = sorted(captures[::2], key=lambda e: (e.captured_at, str(e.frame_id)))
    first = w.memory.query(w.session.session_id, ObservationQuery(stored_images_only=True, order="asc", limit=2,
        labels=(expected[0].detections[0].label,), text=expected[0].ocr_lines[0].text))
    assert [e.frame_id for e in first.observations] == [e.frame_id for e in expected[:2]]
    assert first.stored_image_ids == frozenset(e.frame_id for e in expected[:2])
    second = w.memory.query(w.session.session_id, ObservationQuery(stored_images_only=True, order="asc", limit=2, cursor=first.next_cursor))
    assert [e.frame_id for e in second.observations] == [expected[2].frame_id]
    assert second.next_cursor is None
    ev = expected[0]
    assert w.images.read(w.session.session_id, ev.frame_id, ev.captured_at)
    w.clock.advance(1)
    refreshed = ev.model_copy(update={"captured_at": w.clock()})
    assert w.memory.refresh(refreshed, retention=TTL, now=w.clock())
    assert not w.memory.record(refreshed, consent=w.registry.consent_for(w.session.session_id), session_active=True, retention=TTL, now=w.clock())
    assert w.images.store(refreshed, w.preview)
    assert w.images.read(w.session.session_id, ev.frame_id, ev.captured_at) is None
    assert w.images.read(w.session.session_id, ev.frame_id, refreshed.captured_at)
    w.consent(image_storage=False)
    assert not w.memory.query(w.session.session_id, ObservationQuery(stored_images_only=True)).observations
    assert len(w.memory.query(w.session.session_id, ObservationQuery()).observations) == 5


def test_timeline_api_availability_filters_and_capture_bound_jpeg(images_world, monkeypatch):
    from app.api.deps import get_visual_memory
    w = images_world
    missing, stored = w.seed(), w.seed()
    assert w.images.store(stored, w.preview)
    monkeypatch.setenv("PRIVATE_IMAGE_STORAGE_ENABLED", "true")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_session_registry] = lambda: w.registry
    app.dependency_overrides[get_visual_memory] = lambda: w.memory
    app.state.private_images = w.images
    viewer = w.registry.issue_viewer_credential(w.session.session_id)
    headers = {"Authorization": "Bearer " + viewer.access_token}
    path = f"/api/v1/sessions/{w.session.session_id}/observations"
    client = TestClient(app)  # no lifespan or real model loading
    try:
        page = client.get(path, headers=headers).json()
        availability = {row["observation_id"]: row["has_stored_image"] for row in page["observations"]}
        assert availability == {str(missing.frame_id): False, str(stored.frame_id): True}
        filtered = client.get(path, headers=headers, params={"stored_images_only": True}).json()
        assert [row["observation_id"] for row in filtered["observations"]] == [str(stored.frame_id)]
        image_path = path + f"/{stored.frame_id}/image"
        assert client.get(image_path, headers=headers, params={"captured_at": stored.captured_at.isoformat()}).status_code == 200
        assert client.get(image_path, headers=headers, params={"captured_at": (stored.captured_at-timedelta(seconds=1)).isoformat()}).status_code == 404
        monkeypatch.setenv("PRIVATE_IMAGE_STORAGE_ENABLED", "false")
        get_settings.cache_clear()
        disabled = client.get(path, headers=headers).json()
        assert len(disabled["observations"]) == 2
        assert not any(row["has_stored_image"] for row in disabled["observations"])
        assert client.get(path, headers=headers, params={"stored_images_only": True}).json()["observations"] == []
    finally:
        client.close()
