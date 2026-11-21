"""Unit tests for scripts/demo_env_reset.py (tmp_path only; never touches the real .env)."""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

import demo_env_reset as mod  # noqa: E402

SECRET = "s3cr3t-" + "y" * 40


def _live_env(newline: str = "\n") -> str:
    lines = [
        "# local demo",
        "APP_ENV=development",
        f"LIVEKIT_API_SECRET={SECRET}",
        "VOICE_QUESTIONS_ENABLED=true",
        "STT_PROVIDER=faster_whisper",
        "VLM_PROVIDER=smolvlm",
        "FRAME_INGESTION_ENABLED=true",
        "LIVEKIT_FRAME_SAMPLER_ENABLED=true",
        "MEDIA_STREAMING_ENABLED=true",
    ]
    return newline.join(lines) + newline


def test_resets_only_the_five_gates(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(_live_env(), encoding="utf-8")
    out: list[str] = []
    assert mod.reset_env_file(env, echo=out.append) == 0
    values = mod.parse_env(env.read_text(encoding="utf-8"))
    assert values["VOICE_QUESTIONS_ENABLED"] == "false"
    assert values["STT_PROVIDER"] == "none"
    assert values["VLM_PROVIDER"] == "mock"
    assert values["FRAME_INGESTION_ENABLED"] == "false"
    assert values["LIVEKIT_FRAME_SAMPLER_ENABLED"] == "false"
    # untouched: other keys (streaming is handled by sync_backend_livekit_env --streaming off)
    assert values["MEDIA_STREAMING_ENABLED"] == "true"
    assert values["LIVEKIT_API_SECRET"] == SECRET
    assert env.read_text(encoding="utf-8").startswith("# local demo\nAPP_ENV=development\n")
    printed = "\n".join(out)
    assert "STT_PROVIDER: faster_whisper -> none" in printed
    assert SECRET not in printed
    assert "LIVEKIT_API_SECRET" not in printed


def test_noop_when_already_safe_keeps_file_bytes(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    text = "A=1\r\n" + "".join(f"{k}={v}\r\n" for k, v in mod.SAFE_VALUES.items())
    env.write_bytes(text.encode("utf-8"))
    out: list[str] = []
    mod.reset_env_file(env, echo=out.append)
    assert env.read_bytes() == text.encode("utf-8")
    assert out == ["OK .env: requested demo gates already set."]


def test_missing_keys_are_appended_and_reported(tmp_path: Path) -> None:
    new_text, changes = mod.reset_env_text("APP_ENV=development\nVLM_PROVIDER=mock\n")
    assert ("VLM_PROVIDER", "mock", "mock") not in changes
    assert ("STT_PROVIDER", None, "none") in changes
    assert "APP_ENV=development" in new_text
    assert mod.parse_env(new_text)["VOICE_QUESTIONS_ENABLED"] == "false"


def test_crlf_and_duplicates_are_handled(tmp_path: Path) -> None:
    text = _live_env("\r\n") + "STT_PROVIDER=whisper_again\r\n"
    new_text, _ = mod.reset_env_text(text)
    assert "\r\n" in new_text
    assert new_text.count("STT_PROVIDER=") == 1


def test_missing_file_is_not_created(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    out: list[str] = []
    assert mod.reset_env_file(env, echo=out.append) == 0
    assert not env.exists()


def test_safe_values_never_enable_ingest_or_sampler() -> None:
    assert mod.SAFE_VALUES["FRAME_INGESTION_ENABLED"] == "false"
    assert mod.SAFE_VALUES["LIVEKIT_FRAME_SAMPLER_ENABLED"] == "false"
    assert "MEDIA_STREAMING_ENABLED" not in mod.SAFE_VALUES


def test_vision_mode_edits_only_ingest_and_sampler_without_printing_secrets(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        f"LIVEKIT_API_SECRET={SECRET}\nFRAME_INGESTION_ENABLED=false\n"
        "LIVEKIT_FRAME_SAMPLER_ENABLED=false\nMEDIA_STREAMING_ENABLED=true\n",
        encoding="utf-8",
    )
    out: list[str] = []
    assert mod.set_demo_env_file(
        env, mod.VISION_VALUES, action="enabled vision in", echo=out.append
    ) == 0
    values = mod.parse_env(env.read_text(encoding="utf-8"))
    assert values["FRAME_INGESTION_ENABLED"] == "true"
    assert values["LIVEKIT_FRAME_SAMPLER_ENABLED"] == "true"
    assert values["MEDIA_STREAMING_ENABLED"] == "true"
    assert values["LIVEKIT_API_SECRET"] == SECRET
    printed = "\n".join(out)
    assert "FRAME_INGESTION_ENABLED: false -> true" in printed
    assert "LIVEKIT_FRAME_SAMPLER_ENABLED: false -> true" in printed
    assert SECRET not in printed
    assert "LIVEKIT_API_SECRET" not in printed


def test_demo_start_vision_switch_runs_after_streaming_sync() -> None:
    script = (_SCRIPTS / "demo_start.ps1").read_text(encoding="utf-8")
    assert "[switch]$Vision" in script
    assert script.index("--streaming', 'on'") < script.index("--vision-on")
    assert "scripts\\demo_env_reset.py" in script
