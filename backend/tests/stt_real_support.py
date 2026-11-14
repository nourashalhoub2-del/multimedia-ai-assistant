"""Opt-in real faster-whisper inference (Task 33). No implicit model download."""

from __future__ import annotations

import os

import pytest


def stt_env_ready() -> bool:
    return bool(os.environ.get("STT_MODEL_DIR"))


def require_real_stt() -> None:
    pytest.importorskip("faster_whisper")
    if not stt_env_ready():
        pytest.skip("STT_MODEL_DIR not set (absolute path to local faster-whisper weights)")
    if os.environ.get("STT_REAL_INTEGRATION") != "1":
        pytest.skip("STT_REAL_INTEGRATION=1 not set")


def build_faster_whisper_stt():
    from app.services.speech.providers import FasterWhisperStt

    return FasterWhisperStt(
        os.environ["STT_MODEL_DIR"],
        device=os.environ.get("STT_DEVICE", "cpu"),
        compute_type=os.environ.get("STT_COMPUTE_TYPE", "int8"),
        model_size=os.environ.get("STT_MODEL_SIZE", "tiny"),
        max_concurrent=1,
    )
