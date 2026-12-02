"""Task 34 — Piper readiness and capabilities Arabic demo gating."""

from __future__ import annotations

from pathlib import Path

from app.config import get_settings
from app.services.speech.piper_readiness import assess_piper
from tests.test_capabilities_and_runtime import make_client  # noqa: F401


def test_assess_piper_none_when_tts_disabled(monkeypatch) -> None:
    monkeypatch.setenv("TTS_PROVIDER", "none")
    get_settings.cache_clear()
    assert assess_piper(get_settings()) is None
    get_settings.cache_clear()


def test_arabic_experimental_when_voice_files_exist(monkeypatch, tmp_path: Path) -> None:
    settings = get_settings()
    exe = tmp_path / "piper.exe"
    exe.write_bytes(b"stub")
    en = tmp_path / "en.onnx"
    en.write_bytes(b"model")
    Path(str(en) + ".json").write_text("{}", encoding="utf-8")
    ar = tmp_path / "ar.onnx"
    ar.write_bytes(b"model")
    Path(str(ar) + ".json").write_text("{}", encoding="utf-8")
    settings.tts_provider = "piper"  # type: ignore[misc]
    settings.piper_executable = str(exe)
    settings.piper_voice_en = str(en)
    settings.piper_voice_ar = str(ar)
    settings.piper_ar_voice_certified = False
    row = assess_piper(settings)
    assert row is not None
    assert row.arabic_demo_status == "experimental"
    assert "arabic_listening_checklist_pending" in row.checklist


def test_arabic_certified_requires_team_flag(tmp_path: Path) -> None:
    settings = get_settings()
    exe = tmp_path / "piper.exe"
    exe.write_bytes(b"stub")
    ar = tmp_path / "ar.onnx"
    ar.write_bytes(b"model")
    Path(str(ar) + ".json").write_text("{}", encoding="utf-8")
    settings.tts_provider = "piper"
    settings.piper_executable = str(exe)
    settings.piper_voice_ar = str(ar)
    settings.piper_ar_voice_certified = True
    settings.piper_ar_license_acknowledged = True
    row = assess_piper(settings)
    assert row.arabic_demo_status == "certified"
    assert "arabic_listening_checklist_complete" in row.checklist


def test_capabilities_exposes_tts_arabic_block(make_client, tmp_path: Path) -> None:
    exe = tmp_path / "piper.exe"
    exe.write_bytes(b"stub")
    en = tmp_path / "en.onnx"
    en.write_bytes(b"x")
    Path(str(en) + ".json").write_text("{}", encoding="utf-8")
    with make_client(
        TTS_PROVIDER="piper",
        PIPER_EXECUTABLE=str(exe),
        PIPER_VOICE_EN=str(en),
    ) as client:
        block = client.get("/api/v1/capabilities").json().get("text_to_speech_arabic")
    assert block is not None
    assert block["demo_status"] == "not_configured"
    assert block["english_configured"] is True
