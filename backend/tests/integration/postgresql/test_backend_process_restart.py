"""All three PostgreSQL adapters survive two separate application processes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.postgresql

# Run actual app lifespans in independent interpreters. Only synthetic evidence
# and existing local OpenCLIP weights are used; credentials stay in pipes/env.
WORKER = r'''
import json, os, sys
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
from app.config import Settings
from tests.hermetic_env import make_hermetic
from app.config import _REPO_ROOT
make_hermetic(Settings, _REPO_ROOT)
os.environ.update(APP_ENV='test', SESSION_AUTH_MODE='enforced',
    DATABASE_URL=os.environ['TEST_DATABASE_URL'],
    SESSION_REGISTRY_BACKEND='postgres', SESSION_STORE_BACKEND='postgres',
    VISUAL_MEMORY_BACKEND='postgres', VISUAL_MEMORY_RETENTION_SECONDS='180')
from fastapi.testclient import TestClient
from app.main import create_app
from app.api.deps import get_session_registry, get_memory_store, get_visual_memory
from app.schemas.sessions import ConsentInput
from app.schemas.evidence import AnalysisRun
from tests.fixtures.evidence import sample_pipeline_evidence

with TestClient(create_app()) as client:
    assert client.get('/api/v1/health').status_code == 200
    registry, store, memory = get_session_registry(), get_memory_store(), get_visual_memory()
    if sys.argv[1] == 'write':
        from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider
        provider = OpenClipEmbeddingProvider(os.environ['VIEWSENSE_REAL_OPENCLIP_CHECKPOINT'], device='cpu')
        vector = provider.embed_rgb(bytes([128, 64, 32] * (32 * 32)), 32, 32)
        session, credential = registry.create_session(ConsentInput(policy_version='phase7b-test', camera=True))
        other, _ = registry.create_session(ConsentInput(policy_version='phase7b-test', camera=True))
        now = datetime.now(timezone.utc)
        ev = sample_pipeline_evidence(frame_id=uuid4(), session_id=session.session_id,
            captured_at=now-timedelta(minutes=2), ocr_text='PHASE7B EXIT')
        ev.clip_embedding = vector
        ev.provenance.embedding = AnalysisRun(provider=provider.name, model_version=provider.model_version, status='ok')
        store.add_frame(ev)
        assert memory.record(ev, consent=session.consent, session_active=True,
            retention=timedelta(hours=1), now=now)
        result = dict(session=str(session.session_id), other=str(other.session_id),
            frame=str(ev.frame_id), token=credential.access_token, vector=vector,
            captured_at=ev.captured_at.isoformat())
    else:
        result = json.load(sys.stdin)
        sid, other, fid = UUID(result['session']), UUID(result['other']), UUID(result['frame'])
        captured = datetime.fromisoformat(result['captured_at'])
        assert registry.authenticate(result['token']).session_id == sid
        assert registry.get_session(sid).consent.camera
        frames = store.list_recent_frame_evidence(sid, limit=5)
        assert len(frames) == 1 and frames[0].frame_id == fid
        assert frames[0].ocr_lines[0].text == 'PHASE7B EXIT'
        assert frames[0].clip_embedding == result['vector']
        assert store.list_recent_frame_evidence(other, limit=5) == []
        assert memory.search(sid, 'PHASE7B')[0].frame_id == fid
        assert memory.search(other, 'PHASE7B') == []
        hits = memory.search_similar(sid, result['vector'],
            since=captured-timedelta(seconds=1), until=captured+timedelta(seconds=1))
        assert len(hits) == 1 and hits[0].frame_id == fid and abs(hits[0].distance) < 1e-6
        assert memory.search_similar(other, result['vector']) == []
        assert memory.search_similar(sid, result['vector'], since=captured+timedelta(seconds=1)) == []
        assert memory.recent(sid, since=captured-timedelta(seconds=1), before=captured+timedelta(seconds=1))[0].frame_id == fid
        assert memory.recent(sid, before=captured-timedelta(seconds=1)) == []
        assert memory.fetch_observations(other, [fid]) == []
        deadline = captured + timedelta(seconds=180)
        (stored_deadline,), = registry._db.execute(
            'SELECT purge_after FROM visual_observations WHERE observation_id=%s', (fid,))
        assert stored_deadline == deadline
        memory._clock = lambda: deadline
        store._clock = lambda: deadline
        assert memory.recent(sid) == []
        assert memory.search_similar(sid, result['vector']) == []
        assert store.list_frames(sid).frames == []
        assert memory.purge_expired(deadline) >= 1
        assert registry.authenticate(result['token']).session_id == sid
        result = {'verified': True}
print(json.dumps(result))
'''


def test_metadata_and_real_embedding_survive_backend_process_restart(pg_migrated: str) -> None:
    from tests.integration.postgresql.pg_safety import assert_pg_integration_allowed

    assert_pg_integration_allowed(pg_migrated)
    checkpoint = os.environ.get("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT", "")
    if not checkpoint or not Path(checkpoint).exists():
        pytest.skip("VIEWSENSE_REAL_OPENCLIP_CHECKPOINT not set or missing")
    env = dict(os.environ, TEST_DATABASE_URL=pg_migrated, HF_HUB_OFFLINE="1")
    backend = Path(__file__).resolve().parents[3]

    def run(phase: str, payload: str = "") -> str:
        process = subprocess.run(
            [sys.executable, "-B", "-c", WORKER, phase], cwd=backend,
            env=env, input=payload, text=True, capture_output=True, timeout=180,
        )
        # Never include stdout: the write phase contains a disposable bearer token.
        assert process.returncode == 0, process.stderr
        return process.stdout.strip().splitlines()[-1]

    persisted = run("write")
    assert json.loads(run("read", persisted)) == {"verified": True}
