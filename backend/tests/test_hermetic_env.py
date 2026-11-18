"""Regression: a developer .env / exported flags must not change test defaults.

On 2026-11-18, 11 tests failed only because the local root .env contained
MEDIA_STREAMING_ENABLED=true and LIVEKIT_ROOM_CONTROL=livekit.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic_settings import SettingsConfigDict

from app import config as app_config
from app.config import Settings, get_settings
from tests.hermetic_env import OPT_IN_VAR, is_locator, make_hermetic

_DEV_ENV = (
    "MEDIA_STREAMING_ENABLED=true\n"
    "LIVEKIT_ROOM_CONTROL=livekit\n"
    "LIVEKIT_URL=ws://192.0.2.10:7880\n"
    "LIVEKIT_API_KEY=devkey\n"
    "LIVEKIT_API_SECRET=0123456789abcdef0123456789abcdef\n"
)


def _fake_repo(tmp_path: Path) -> Path:
    """A repo root with the real .env.example and a developer .env that turns streaming on."""
    (tmp_path / ".env.example").write_text(
        (app_config._REPO_ROOT / ".env.example").read_text(encoding="utf-8"), encoding="utf-8"
    )
    (tmp_path / ".env").write_text(_DEV_ENV, encoding="utf-8")
    return tmp_path


def _settings_class():
    """Fresh Settings subclass reading the same files as production (template, then .env)."""

    class _Probe(Settings):
        model_config = SettingsConfigDict(**{**Settings.model_config})

    return _Probe


def test_suite_settings_never_read_the_repo_root_env() -> None:
    files = [Path(p) for p in Settings.model_config["env_file"]]
    assert files == [app_config._REPO_ROOT / ".env.example"]
    assert not get_settings().media_streaming_enabled
    assert get_settings().livekit_room_control != "livekit"


def test_temp_dotenv_with_streaming_true_still_reads_defaults(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path)
    probe = _settings_class()

    # Control: reading template + .env, exactly like production, picks the .env up...
    probe.model_config["env_file"] = (repo / ".env.example", repo / ".env")
    leaked = probe()
    assert leaked.media_streaming_enabled is True
    assert leaked.livekit_room_control == "livekit"

    # ...and the hermetic test configuration ignores it.
    make_hermetic(probe, repo, environ={})
    isolated = probe()
    assert isolated.media_streaming_enabled is False
    assert isolated.livekit_room_control != "livekit"


def test_exported_behaviour_flags_are_cleared_but_locators_kept() -> None:
    environ = {
        "MEDIA_STREAMING_ENABLED": "true",
        "LIVEKIT_ROOM_CONTROL": "livekit",
        "VLM_PROVIDER": "local_smol",
        "SMOL_VLM_MODEL_PATH": "C:/models/smol",
        "LIVEKIT_URL": "ws://192.0.2.10:7880",
        "UNRELATED": "kept",
    }
    cleared = make_hermetic(_settings_class(), app_config._REPO_ROOT, environ=environ)
    assert {"MEDIA_STREAMING_ENABLED", "LIVEKIT_ROOM_CONTROL", "VLM_PROVIDER"} <= set(cleared)
    # Credentials change behaviour (livekit_is_configured) and are cleared too.
    assert environ == {"SMOL_VLM_MODEL_PATH": "C:/models/smol", "UNRELATED": "kept"}
    assert is_locator("VISION_OCR_DET_MODEL_DIR") and not is_locator("VISION_OCR")
    assert not is_locator("LIVEKIT_API_SECRET")


def test_real_livekit_opt_in_keeps_credentials_only() -> None:
    environ = {
        "LIVEKIT_INTEGRATION": "1",
        "LIVEKIT_URL": "ws://192.0.2.10:7880",
        "LIVEKIT_API_KEY": "devkey",
        "LIVEKIT_API_SECRET": "secret",
        "MEDIA_STREAMING_ENABLED": "true",
    }
    make_hermetic(_settings_class(), app_config._REPO_ROOT, environ=environ)
    assert "MEDIA_STREAMING_ENABLED" not in environ
    assert {"LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"} <= set(environ)


def test_opt_in_keeps_dotenv_loading(tmp_path: Path) -> None:
    repo = _fake_repo(tmp_path)
    probe = _settings_class()
    probe.model_config["env_file"] = (repo / ".env.example", repo / ".env")
    environ = {OPT_IN_VAR: "1", "MEDIA_STREAMING_ENABLED": "true"}
    assert make_hermetic(probe, repo, environ=environ) == []
    assert "MEDIA_STREAMING_ENABLED" in environ
    assert probe().media_streaming_enabled is True


def test_monkeypatched_env_still_reaches_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MEDIA_STREAMING_ENABLED", "true")
    get_settings.cache_clear()
    try:
        assert get_settings().media_streaming_enabled is True
    finally:
        get_settings.cache_clear()
