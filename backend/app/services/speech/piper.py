"""Piper text-to-speech adapter (local executable + local voice files). NOT VERIFIED.

Piper is not installed and no voices exist on the development PC. This adapter:
  * runs the executable directly (no shell); text is passed on stdin, never as
    a command-line argument (no injection, nothing visible in process lists);
  * requires absolute, existing paths for the executable and each voice model
    (and its ``.onnx.json`` config): nothing is downloaded;
  * bounds runtime (timeout, process killed) and output size (bytes read are
    capped), then validates the produced WAV (format, rate, duration);
  * maps speech rate to Piper's ``--length_scale`` (1 / rate);
  * reports failures as ``SpeechUnavailable`` with a path-free ``reason``.
"""

from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path

from app.services.speech.audio import AudioLimits, AudioValidationError, validate_wav
from app.services.speech.providers import SPEECH_LANGUAGES, SpeechUnavailable, SynthesizedSpeech, UnsupportedSpeechLanguage

OUTPUT_LIMITS = AudioLimits(max_bytes=4 * 1024 * 1024, max_seconds=90.0, min_seconds=0.05)


def _unavailable(message: str, reason: str) -> SpeechUnavailable:
    exc = SpeechUnavailable(message)
    exc.reason = reason  # type: ignore[attr-defined]
    return exc


def _abs_file(value: str | Path, what: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute() or not path.is_file():
        raise _unavailable(f"{what} must be an existing absolute local file", "model_files_missing")
    return path


class PiperTts:
    name = "piper"

    def __init__(
        self,
        executable: str | Path,
        voices: dict[str, str | Path],
        *,
        timeout_seconds: float = 15.0,
        max_output_bytes: int = OUTPUT_LIMITS.max_bytes,
        pre_args: list[str] | None = None,
    ) -> None:
        self._exe = _abs_file(executable, "Piper executable")
        if not voices:
            raise _unavailable("no Piper voices configured", "model_files_missing")
        self._voices: dict[str, Path] = {}
        for language, model in voices.items():
            if language not in SPEECH_LANGUAGES:
                raise _unavailable("unsupported voice language", "language_unavailable")
            path = _abs_file(model, "Piper voice model")
            if not Path(str(path) + ".json").is_file():
                raise _unavailable("Piper voice config (.onnx.json) is missing", "model_files_missing")
            self._voices[language] = path
        self._timeout = timeout_seconds
        self._max_bytes = max_output_bytes
        # Development/test hook: arguments placed BEFORE Piper's own (e.g. a script
        # path when ``executable`` is an interpreter). Never user-controlled.
        self._pre = list(pre_args or [])

    def voices(self) -> dict[str, str]:
        return {lang: path.stem for lang, path in self._voices.items()}

    def synthesize(self, text: str, language: str, *, rate: float) -> SynthesizedSpeech:
        if language not in self._voices:
            raise UnsupportedSpeechLanguage(language)
        if not text.strip():
            raise ValueError("nothing to synthesize")
        length_scale = f"{1.0 / max(0.25, min(4.0, rate)):.3f}"
        cmd = [str(self._exe), *self._pre, "--model", str(self._voices[language]),
               "--output_file", "-", "--length_scale", length_scale]
        env = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP")}
        try:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, env=env, shell=False)
        except OSError as exc:
            raise _unavailable("Piper could not be started", "runtime_failed") from exc

        out = bytearray()
        overflow = threading.Event()

        def reader() -> None:
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    return
                if len(out) + len(chunk) > self._max_bytes:
                    overflow.set()
                    proc.kill()
                    return
                out.extend(chunk)

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        try:
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
        except OSError:
            pass  # the process exited early; handled below
        try:
            code = proc.wait(timeout=self._timeout)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.wait()
            raise _unavailable("Piper timed out", "timeout") from exc
        finally:
            thread.join(2)
        if overflow.is_set():
            raise _unavailable("Piper output exceeded the size limit", "output_too_large")
        if code != 0:
            raise _unavailable("Piper failed", "runtime_failed")
        try:
            audio = validate_wav(bytes(out), limits=OUTPUT_LIMITS)
        except AudioValidationError as exc:
            raise _unavailable("Piper produced invalid audio", "invalid_output") from exc
        return SynthesizedSpeech(
            wav=bytes(out), language=language, voice=self._voices[language].stem,
            sample_rate=audio.sample_rate, characters=len(text),
        )
