"""Real PostgreSQL/auth/image reads; uniquely owned synthetic sessions, no resets."""
from datetime import timedelta
from types import SimpleNamespace
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.api.deps import get_question_service, get_session_registry, get_memory_store
from app.config import Settings, get_settings
from app.main import create_app
from app.schemas.evidence import ObjectDetection, BoundingBox
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from app.services.vlm import historical_scene as module
from tests.integration.postgresql.test_private_image_storage import images_world, TTL  # noqa: F401

pytestmark = pytest.mark.postgresql
QUESTION = "Describe the scene you saw earlier."


@pytest.fixture
def scene_world(images_world, monkeypatch):
    w = images_world
    ev = w.seed()
    ev.detections[0].label = "chair"
    ev.detections[0].confidence = .95
    assert w.memory.refresh(ev, retention=TTL, now=w.clock())
    assert w.images.store(ev, w.preview)
    w.clock.advance(30)
    store = MemoryStore()
    store.add_frame(ev)
    settings = Settings(_env_file=None, APP_ENV="test", VLM_PROVIDER="local_smol",
        SESSION_AUTH_MODE="enforced", PRIVATE_IMAGE_STORAGE_ENABLED=True,
        SMOL_VLM_HISTORICAL_SCENES_ENABLED=True, ARABIC_ANSWER_DRAFT_ENABLED=True)
    provider = SmolVlmProvider(Path("unused"), clock=w.clock, grounded_arabic=True)
    provider._loaded = object()
    monkeypatch.setattr(provider, "_ensure_runtime", lambda: None)
    calls = []
    def run(*args, **kwargs):
        calls.append(kwargs)
        return "There is a chair.", "medium"
    monkeypatch.setattr(module, "run_smol_vlm_inference", run)
    app = create_app()
    def service(request: Request):
        result = get_question_service(store=store, vlm=provider, settings=settings, memory=w.memory,
            ingestion=None, registry=w.registry, request=request)
        result._clock = w.clock
        return result
    app.state.private_images = w.images
    app.dependency_overrides.update({get_settings: lambda: settings, get_question_service: service,
        get_session_registry: lambda: w.registry, get_memory_store: lambda: store})
    client = TestClient(app)  # no lifespan, no real server/model loading
    def ask(question=QUESTION, language="en", token=w.token, session_id=w.session.session_id):
        return client.post("/api/v1/questions", headers={"Authorization": "Bearer "+token},
            json={"session_id": str(session_id), "question_text": question, "language": language})
    try:
        yield SimpleNamespace(w=w, ev=ev, store=store, settings=settings, provider=provider,
                              app=app, client=client, ask=ask, calls=calls)
    finally:
        client.close()


def test_real_sql_exact_snapshot_pixels_citation_and_one_image(scene_world):
    s = scene_world
    # Current metadata without JPEGs cannot crowd out the one older stored image.
    for _ in range(25):
        s.store.add_frame(s.w.seed())
    response = s.ask()
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["uncertainty"]["reason_code"] == "historical_model_answer"
    assert result["evidence_refs"][0]["frame_id"] == str(s.ev.frame_id)
    assert result["evidence_refs"][0]["captured_at"] == s.ev.captured_at.isoformat().replace("+00:00", "Z")
    assert len(s.calls) == 1
    from PIL import Image
    from io import BytesIO
    jpeg = s.w.images.read(s.ev.session_id, s.ev.frame_id, s.ev.captured_at)
    with Image.open(BytesIO(jpeg)) as image:
        assert s.calls[0]["rgb"] == image.convert("RGB").tobytes()
    assert s.calls[0]["max_new_tokens"] == 32 and s.calls[0]["timeout_seconds"] == 6
    assert s.w.images.read_snapshot(s.w.other.session_id, s.ev.frame_id, s.ev.captured_at) is None
    assert s.w.images.read_snapshot(s.ev.session_id, s.ev.frame_id, s.ev.captured_at+timedelta(seconds=1)) is None


@pytest.mark.parametrize("action", ["revoke", "regrant", "delete", "refresh", "enrich", "expire", "end", "credential"])
def test_real_sql_invalidation_during_generation(scene_world, monkeypatch, action):
    s = scene_world
    def run(*args, **kwargs):
        w = s.w
        if action in ("revoke", "regrant"):
            w.consent(image_storage=False)
            if action == "regrant": w.consent(image_storage=True)
        elif action == "delete":
            w.images.delete(s.ev.session_id, s.ev.frame_id)
        elif action in ("refresh", "enrich"):
            changed = s.ev.model_copy(deep=True)
            if action == "refresh": changed.captured_at = w.clock()
            else: changed.ocr_lines = []
            assert w.memory.refresh(changed, retention=TTL, now=w.clock())
        elif action == "expire":
            w.clock.advance(150)
        elif action == "end":
            w.registry.end_session(s.ev.session_id)
        else:
            w.db.execute("UPDATE session_credentials SET revoked_at=%s WHERE session_id=%s", (w.clock(), s.ev.session_id))
        return "There is a chair.", "medium"
    monkeypatch.setattr(module, "run_smol_vlm_inference", run)
    response = s.ask()
    if action in ("end", "credential"):
        assert response.status_code in (401, 410), response.text
    else:
        assert response.status_code == 200, response.text
        assert response.json()["uncertainty"]["reason_code"] == "historical_image_invalidated"
        if action == "expire": assert response.json()["evidence_refs"] == []


def test_missing_jpeg_and_disabled_flag_are_templates(scene_world):
    s = scene_world
    s.w.images.delete(s.ev.session_id, s.ev.frame_id)
    assert s.ask().json()["uncertainty"]["reason_code"] == "historical_image_deleted_or_blocked"
    s.settings.smol_vlm_historical_scenes_enabled = False
    assert s.ask().json()["uncertainty"]["reason_code"] != "historical_model_answer"
    assert not s.calls


def test_foreign_missing_and_viewer_credentials_cannot_generate(scene_world):
    s = scene_world
    assert s.ask(token=s.w.other_token).status_code == 403
    viewer = s.w.registry.issue_viewer_credential(s.ev.session_id)
    assert s.ask(token=viewer.access_token).status_code == 403
    assert s.client.post("/api/v1/questions", json={"session_id": str(s.ev.session_id),
        "question_text": QUESTION, "language": "en"}).status_code == 401
    assert not s.calls


@pytest.mark.parametrize("question,language", [
    ("Did you see a chair before?", "en"),
    ("How many chairs did you see earlier?", "en"),
    ("What text did you read earlier?", "en"),
    ("What room number did you see earlier?", "en"),
    ("Is it safe to walk forward?", "en"),
    ("ماذا رأيت سابقا؟", "ar"),
])
def test_existing_deterministic_routes_do_not_generate(scene_world, question, language):
    s = scene_world
    response = s.ask(question, language)
    assert response.status_code == 200, response.text
    assert response.json()["uncertainty"]["reason_code"] != "historical_model_answer"
    assert not s.calls


def test_next_reliable_retained_candidate_reaches_single_generation(scene_world):
    s = scene_world
    newer = s.w.seed()
    newer.detections[0].label = "chair"
    newer.detections[0].confidence = .69
    assert s.w.memory.refresh(newer, retention=TTL, now=s.w.clock())
    assert s.w.images.store(newer, s.w.preview)
    s.store.add_frame(newer)
    s.w.clock.advance(16)
    response = s.ask()
    assert response.status_code == 200, response.text
    assert response.json()["uncertainty"]["reason_code"] == "historical_model_answer"
    assert response.json()["evidence_refs"][0]["frame_id"] == str(s.ev.frame_id)
    assert len(s.calls) == 1


def test_offline_real_model_retained_jpegs(images_world, monkeypatch):
    """Opt-in actual weights + real PostgreSQL JPEGs; records raw/final separately."""
    import os
    import json
    import time
    from PIL import Image
    from app.schemas.vlm import EvidenceFrame, QuestionContext
    from app.services.vlm.smol_vlm_runtime import load_smol_vlm
    from benchmarks.sysinfo import peak_rss_bytes

    if os.environ.get("VIEWSENSE_REAL_SMOL_VLM") != "1":
        pytest.skip("VIEWSENSE_REAL_SMOL_VLM=1 required for real offline generation")
    root = Path(__file__).resolve().parents[4]
    weights = Path(os.environ["SMOL_VLM_MODEL_PATH"])
    data = {x["id"]: x for x in json.loads((root/"backend/benchmarks/data/real_vision_evidence.json").read_text())["images"]}
    w = images_world
    monkeypatch.setattr(w.images._anonymizer, "_faces", lambda gray: [])
    provider = SmolVlmProvider(weights, clock=w.clock)
    started = time.perf_counter()
    provider._loaded = load_smol_vlm(weights)
    results = {"model_load_seconds": time.perf_counter()-started, "rows": []}
    original = module.run_smol_vlm_inference
    captured = {}
    original_generate = provider._loaded.model.generate
    def recording_generate(**kwargs):
        output = original_generate(**kwargs)
        generated = output[0][kwargs["input_ids"].shape[-1]:]
        captured.update(raw_answer=provider._loaded.processor.decode(generated, skip_special_tokens=True).strip(),
                        generated_tokens=int(generated.shape[-1]))
        return output
    monkeypatch.setattr(provider._loaded.model, "generate", recording_generate)
    def recording(*args, **kwargs):
        captured.update(max_new_tokens=kwargs["max_new_tokens"], timeout_seconds=kwargs["timeout_seconds"],
                        rgb_bytes=len(kwargs["rgb"]), dimensions=[kwargs["width"], kwargs["height"]])
        output = original(*args, **kwargs)
        captured["raw_answer"] = output[0]
        return output
    monkeypatch.setattr(module, "run_smol_vlm_inference", recording)
    def authorize(sid):
        principal = w.registry.authenticate(w.token)
        assert principal.session_id == sid and principal.role == "owner"
    try:
        for name in ("office_clean", "laptop_clean"):
            ev = w.seed()
            item = data[name]
            ev.ocr_lines = []
            ev.detections = [ObjectDetection(label=x["label"], confidence=x["confidence"], bbox=BoundingBox(
                x_min=x["bbox"][0], y_min=x["bbox"][1], x_max=x["bbox"][2], y_max=x["bbox"][3])) for x in item["detections"]]
            with Image.open(root/"backend/benchmarks/fixtures/real"/f"{name}.jpg") as image:
                image = image.convert("RGB"); image.thumbnail((512, 512))
                preview = image.tobytes(), image.width, image.height
            ev.provenance.processed_width, ev.provenance.processed_height = preview[1:]
            assert w.memory.refresh(ev, retention=TTL, now=w.clock())
            assert w.images.store(ev, preview)
            w.clock.advance(30)
            context = QuestionContext(session_id=ev.session_id, question_text=QUESTION, language="en",
                evidence_frames=[EvidenceFrame.from_frame_evidence(ev)], retrieved_frame_ids=[ev.frame_id])
            captured.clear(); started = time.perf_counter()
            result = provider.generate_historical_scene(context, images=w.images, authorize=authorize, memory=w.memory)
            elapsed = time.perf_counter()-started
            assert captured["rgb_bytes"] > 0 and captured["max_new_tokens"] == 32 and captured["timeout_seconds"] == 6
            assert result.evidence_refs and result.evidence_refs[0].frame_id == ev.frame_id
            assert result.uncertainty.reason_code == "historical_model_answer" or result.used_fallback
            results["rows"].append(dict(fixture=name, question=QUESTION, seconds=elapsed,
                decision=result.uncertainty.reason_code, used_fallback=result.used_fallback,
                final_answer=result.answer_text, **captured))
        results["peak_process_rss_mib"] = peak_rss_bytes()/1048576
        destination = os.environ.get("VIEWSENSE_PHASE8C_RESULT")
        if destination:
            Path(destination).write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(json.dumps(results))
    finally:
        provider.close()
