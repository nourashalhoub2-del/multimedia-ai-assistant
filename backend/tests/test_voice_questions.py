"""Voice questions: Piper adapter (REAL subprocesses with stand-in scripts) and the
POST /sessions/{id}/voice-questions route (fake STT/TTS providers).

Not verified: real Piper voices, real faster-whisper models, any microphone.
"""

from __future__ import annotations

import base64
import io
import sys
import textwrap
import threading
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.deps import (
    get_memory_store,
    get_session_registry,
    get_speech_runtime,
    get_speech_runtime_optional,
)
from app.config import get_settings
from app.main import create_app
from app.services.speech.audio import validate_wav
from app.services.speech.piper import PiperTts
from app.services.speech.providers import SpeechUnavailable, SynthesizedSpeech, Transcript


def wav(seconds=1.0, rate=16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x01\x00" * int(seconds * rate))
    return buf.getvalue()


# ----- Piper adapter: real subprocesses ----------------------------------------------------

SCRIPTS = {
    "ok": """
        import sys, wave, io, pathlib
        args = sys.argv[1:]
        text = sys.stdin.buffer.read().decode("utf-8")
        pathlib.Path(__file__).with_suffix(".stdin").write_text(text + "|" + " ".join(args), encoding="utf-8")
        scale = float(args[args.index("--length_scale") + 1])
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
            w.writeframes(b"\\x00\\x00" * int(22050 * 0.05 * len(text) * scale))
        sys.stdout.buffer.write(buf.getvalue())
    """,
    "slow": "import time; time.sleep(10)",
    "huge": "import sys; sys.stdout.buffer.write(b'\\x00' * (6 * 1024 * 1024))",
    "fail": "import sys; sys.exit(3)",
    "garbage": "import sys; sys.stdout.buffer.write(b'not a wav file at all')",
}


@pytest.fixture
def voice_files(tmp_path) -> Path:
    model = tmp_path / "en_US-test-medium.onnx"
    model.write_bytes(b"x")
    Path(str(model) + ".json").write_text("{}")
    return model


def piper(tmp_path, voice, mode, **kw) -> PiperTts:
    script = tmp_path / f"fake_piper_{mode}.py"
    script.write_text(textwrap.dedent(SCRIPTS[mode]), encoding="utf-8")
    return PiperTts(sys.executable, {"en": voice}, pre_args=[str(script)], **kw)


def test_piper_synthesizes_via_stdin_and_rate(tmp_path, voice_files) -> None:
    tts = piper(tmp_path, voice_files, "ok")
    speech = tts.synthesize("Hello; rm -rf / && echo", "en", rate=2.0)
    audio = validate_wav(speech.wav)
    assert audio.sample_rate == 22050 and speech.voice == "en_US-test-medium" and speech.characters == len("Hello; rm -rf / && echo")
    seen = (tmp_path / "fake_piper_ok.stdin").read_text(encoding="utf-8")
    text, args = seen.split("|")
    assert text == "Hello; rm -rf / && echo"  # passed on stdin verbatim, never as an argument
    assert "Hello" not in args and "--length_scale 0.500" in args and "--output_file -" in args


@pytest.mark.parametrize(
    "mode, reason, kw",
    [("slow", "timeout", {"timeout_seconds": 0.5}), ("huge", "output_too_large", {}),
     ("fail", "runtime_failed", {}), ("garbage", "invalid_output", {})],
)
def test_piper_failures_are_bounded_and_coded(tmp_path, voice_files, mode, reason, kw) -> None:
    tts = piper(tmp_path, voice_files, mode, **kw)
    with pytest.raises(SpeechUnavailable) as exc:
        tts.synthesize("Hello", "en", rate=1.0)
    assert exc.value.reason == reason and str(tmp_path) not in str(exc.value)


def test_piper_config_validation(tmp_path, voice_files) -> None:
    with pytest.raises(SpeechUnavailable):
        PiperTts("piper.exe", {"en": voice_files})  # relative path
    no_json = tmp_path / "v.onnx"
    no_json.write_bytes(b"x")
    with pytest.raises(SpeechUnavailable) as exc:
        PiperTts(sys.executable, {"en": no_json})
    assert exc.value.reason == "model_files_missing"
    with pytest.raises(SpeechUnavailable):
        PiperTts(sys.executable, {"fr": voice_files})


# ----- route --------------------------------------------------------------------------------


class FakeStt:
    name, languages = "fake-stt", frozenset({"en", "ar"})

    def __init__(self):
        self.text, self.confidence, self.on_call = "What is in front of me?", 0.9, None

    def transcribe(self, audio, language):
        if self.on_call:
            self.on_call()
        return Transcript(self.text, language, self.confidence)


class FakeTts:
    name = "fake-tts"

    def __init__(self):
        self.error = None
        self.spoken = []

    def voices(self):
        return {"en": "en-test", "ar": "ar-test"}

    def synthesize(self, text, language, *, rate):
        if self.error:
            raise self.error
        self.spoken.append(text)
        return SynthesizedSpeech(wav(0.4, 22050), language, "en-test", 22050, len(text))


class FakeRuntime:
    def __init__(self, stt, tts):
        self.stt, self.tts = stt, tts

    def providers(self):
        return self.stt, self.tts

    def status(self):
        from app.services.speech.runtime import SpeechComponent

        return {"stt": SpeechComponent("fake", "ready"), "tts": SpeechComponent("fake", "ready")}


@pytest.fixture
def voice(monkeypatch, session_registry, memory_store):
    stt, tts = FakeStt(), FakeTts()
    runtime = FakeRuntime(stt, tts)
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SESSION_AUTH_MODE", "enforced")
    monkeypatch.setenv("VOICE_QUESTIONS_ENABLED", "true")
    monkeypatch.setenv("VLM_PROVIDER", "grounded")
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    app.dependency_overrides[get_session_registry] = lambda: session_registry
    app.dependency_overrides[get_speech_runtime] = lambda: runtime
    app.dependency_overrides[get_speech_runtime_optional] = lambda: runtime
    with TestClient(app) as client:
        yield client, stt, tts, runtime, session_registry
    get_settings.cache_clear()


def start(client, mic=True):
    body = client.post("/api/v1/sessions", json={"consent": {"policy_version": "v1", "camera": True, "microphone": mic}}).json()
    return body["session"]["session_id"], {"Authorization": f"Bearer {body['credential']['access_token']}"}


def post(client, sid, auth, data=None, ctype="audio/wav", **params):
    return client.post(f"/api/v1/sessions/{sid}/voice-questions", params=params, content=wav() if data is None else data,
                       headers={**auth, "Content-Type": ctype})


def test_voice_route_not_mounted_by_default(secure_client) -> None:
    assert "/api/v1/sessions/{session_id}/voice-questions" not in {r.path for r in secure_client.app.routes}


def test_voice_refused_outside_development(monkeypatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("VOICE_QUESTIONS_ENABLED", "true")
    monkeypatch.setenv("CORS_ORIGINS", "https://example.invalid")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="VOICE_QUESTIONS_ENABLED"):
            create_app()
    finally:
        get_settings.cache_clear()


def test_full_voice_round_trip_with_spoken_uncertainty(voice) -> None:
    client, stt, tts, _, _ = voice
    sid, auth = start(client)
    r = post(client, sid, auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["transcript"] == "What is in front of me?" and body["transcript_confidence"] == 0.9
    assert body["answer"]["uncertainty"]["reason_code"] == "no_evidence"
    # High uncertainty is spoken, not only shown.
    assert body["spoken_text"].endswith("There is not enough reliable evidence to answer.")
    audio = base64.b64decode(body["speech"]["audio_base64"])
    assert validate_wav(audio).sample_rate == 22050 and body["speech"]["bytes"] == len(audio)
    assert body["speech"]["duration_seconds"] == pytest.approx(0.4, abs=0.01)
    history = client.get("/api/v1/history", params={"session_id": sid}, headers=auth).json()["items"]
    assert history[0]["question_text"] == "What is in front of me?"


def test_speak_false_and_tts_failure_keep_text_answer(voice) -> None:
    client, _, tts, _, _ = voice
    sid, auth = start(client)
    quiet = post(client, sid, auth, speak="false").json()
    assert quiet["speech"] is None and quiet["speech_error"] is None and quiet["answer"]["answer_text"]
    tts.error = RuntimeError("boom")
    failed = post(client, sid, auth).json()
    assert failed["speech"] is None and failed["speech_error"] == "tts_failed" and failed["answer"]["answer_text"]


def test_consent_and_input_checks(voice) -> None:
    client, stt, _, runtime, _ = voice
    sid, auth = start(client, mic=False)
    r = post(client, sid, auth)
    assert r.status_code == 403 and r.json()["error"] == "consent_required"
    sid, auth = start(client)
    assert post(client, sid, auth, ctype="audio/mpeg").status_code == 415
    assert post(client, sid, auth, data=b"RIFFxxxxWAVEjunk").json()["error"].startswith("audio_")
    assert post(client, sid, auth, data=wav(40)).status_code in (413, 422)
    stt.text = "   "
    r = post(client, sid, auth)
    assert r.status_code == 422 and r.json()["error"] == "empty_speech"
    stt.text, stt.confidence = "mumble", 0.1
    assert post(client, sid, auth).json()["error"] == "unintelligible_speech"
    runtime.stt = None
    r = post(client, sid, auth)
    assert r.status_code == 503 and r.json()["error"] == "stt_unavailable"


def test_withdrawal_during_recognition_discards_request(voice) -> None:
    from uuid import UUID

    from app.schemas.sessions import ConsentInput

    client, stt, tts, _, registry = voice
    sid, auth = start(client)
    stt.on_call = lambda: registry.update_consent(UUID(sid), ConsentInput(policy_version="v1", camera=True))
    r = post(client, sid, auth)
    assert r.status_code == 403 and r.json()["error"] == "consent_withdrawn" and tts.spoken == []
    assert client.get("/api/v1/history", params={"session_id": sid}, headers=auth).json()["items"] == []


def test_viewer_and_other_sessions_cannot_submit_audio(voice) -> None:
    client, *_ = voice
    sid, auth = start(client)
    viewer = client.post(f"/api/v1/sessions/{sid}/viewer-grants", headers=auth).json()["credential"]["access_token"]
    assert post(client, sid, {"Authorization": f"Bearer {viewer}"}).status_code == 403
    _, other = start(client)
    assert post(client, sid, other).status_code == 403
    assert client.post(f"/api/v1/sessions/{sid}/voice-questions", content=wav(),
                       headers={"Content-Type": "audio/wav"}).status_code == 401


def test_capabilities_report_speech(voice) -> None:
    client, *_ = voice
    caps = client.get("/api/v1/capabilities").json()
    assert caps["voice_questions_enabled"] is True and caps["speech_to_text"]["state"] == "ready"


def test_arabic_transcription_english_answer_allowed_without_certified_arabic_answers(voice) -> None:
    client, stt, tts, _, _ = voice
    sid, auth = start(client)
    stt.text = "ماذا أمامي؟"
    r = post(client, sid, auth, language="ar", answer_language="en")
    assert r.status_code == 200, r.text
    assert r.json()["answer"]["language"] == "en"
    assert tts.spoken


def test_arabic_answer_language_rejected_until_certified(voice) -> None:
    client, stt, tts, _, _ = voice
    sid, auth = start(client)
    stt.text = "What is ahead?"
    r = post(client, sid, auth, language="en", answer_language="ar")
    assert r.status_code == 422
    assert r.json()["error"] == "unsupported_language"
    assert tts.spoken == []


def test_concurrent_voice_requests_hit_backpressure(voice) -> None:
    client, stt, _, _, _ = voice
    sid, auth = start(client)
    gate, release = threading.Event(), threading.Event()

    def block():
        gate.set()
        release.wait(5)

    stt.on_call = block
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("a", post(client, sid, auth)))
    t.start()
    assert gate.wait(5)
    stt_on = stt.on_call
    stt.on_call = None
    second = post(client, sid, auth)
    stt.on_call = stt_on
    release.set()
    t.join(5)
    assert second.status_code == 503 and second.json()["error"] == "voice_backpressure"
    assert out["a"].status_code == 200
