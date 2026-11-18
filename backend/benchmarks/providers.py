"""Provider sets for the harness.

``mock``: deterministic stand-ins (no model inference) so the harness runs
anywhere. Their timings measure pipeline overhead, NOT model speed.

``real``: built through the production factories (``VisionRuntime``,
``create_vlm_provider``, ``SpeechRuntime``) from the existing env flags. A
stage that is not configured, or whose runtime / local files are missing, is
returned with ``provider=None`` and a reason, and is reported as NOT RUN.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.schemas.vlm import QuestionContext, VlmAnswerDraft
from app.services.speech.providers import SynthesizedSpeech, Transcript
from app.services.vision.providers import RawDetection, RawOcrLine

MOCK_LABEL = "mock — no model inference"


@dataclass
class Stage:
    """One measurable stage and the provider behind it (or why it is absent)."""

    key: str
    provider: Any | None
    name: str
    model_version: str | None = None
    quantization: str | None = None
    note: str | None = None
    reason: str | None = None  # set when provider is None

    @property
    def available(self) -> bool:
        return self.provider is not None

    def describe(self) -> dict:
        return {
            "stage": self.key,
            "provider": self.name,
            "model_version": self.model_version,
            "quantization": self.quantization,
            "status": "available" if self.available else "NOT RUN",
            "note": self.note,
            "reason": self.reason,
        }


# ----- mock stand-ins -----------------------------------------------------------------


class MockDetector:
    name = "mock-detector"
    model_version = "mock"
    labels = frozenset({"chair", "door"})

    def detect(self, image) -> list[RawDetection]:
        return [RawDetection("chair", 0.9, (0.1, 0.2, 0.5, 0.9), normalized=True)]


class MockOcr:
    name = "mock-ocr"
    model_version = "mock"
    languages = frozenset({"en", "ar"})

    def read(self, image, languages) -> list[RawOcrLine]:
        return [RawOcrLine("EXIT", 0.92, (0.1, 0.1, 0.3, 0.2), normalized=True, language="en")]


class ThumbnailEmbedder:
    """Deterministic 512-d embedding from a 13x13 RGB thumbnail (mean-centred, L2).

    A transparent, non-learned baseline for the retrieval metric. It is NOT
    CLIP and says nothing about OpenCLIP quality.
    """

    name = "mock-thumbnail"
    model_version = "thumb13x13-v1"
    dimensions = 512

    def embed_rgb(self, rgb: bytes, width: int, height: int) -> list[float]:
        import numpy as np
        from PIL import Image

        img = Image.frombytes("RGB", (width, height), rgb).resize((13, 13), Image.Resampling.BILINEAR)
        vec = np.asarray(img, dtype=np.float64).reshape(-1) / 255.0  # 507 values
        vec = vec - vec.mean()
        vec = np.concatenate([vec, np.zeros(self.dimensions - vec.size)])
        norm = float(np.linalg.norm(vec))
        if norm == 0.0:
            vec[0] = 1.0
            norm = 1.0
        return (vec / norm).tolist()

    def embed_decoded(self, decoded) -> list[float]:
        return self.embed_rgb(decoded.rgb, decoded.width, decoded.height)


class MockStt:
    name = "mock-stt"
    languages = frozenset({"en", "ar"})

    def transcribe(self, audio, language: str) -> Transcript:
        return Transcript("what is in front of me", language, 0.9)


class MockTts:
    name = "mock-tts"

    def voices(self) -> dict[str, str]:
        return {"en": "mock-en", "ar": "mock-ar"}

    def synthesize(self, text: str, language: str, *, rate: float) -> SynthesizedSpeech:
        return SynthesizedSpeech(b"RIFF", language, self.voices()[language], 22050, len(text))


# ----- VLM call recorder ----------------------------------------------------------------


@dataclass
class VlmCall:
    latency_ms: float
    provider_name: str | None
    used_fallback: bool
    error: str | None
    reason_code: str | None = None  # why/how the provider answered (uncertainty.reason_code)


@dataclass
class RecordingVlm:
    """Wraps a VlmProvider to time calls and expose fallbacks/errors.

    ``QuestionService`` degrades VLM failures to evidence-only templates, which
    would otherwise hide that the model never answered.
    """

    inner: Any
    calls: list[VlmCall] = field(default_factory=list)

    @property
    def provider_name(self) -> str:
        return getattr(self.inner, "provider_name", type(self.inner).__name__)

    def generate_answer(self, context: QuestionContext) -> VlmAnswerDraft:
        started = time.perf_counter()
        try:
            draft = self.inner.generate_answer(context)
        except Exception as exc:
            self.calls.append(VlmCall(_since(started), None, True, type(exc).__name__))
            raise
        self.calls.append(
            VlmCall(
                _since(started), draft.provider_name, draft.used_fallback, None,
                reason_code=draft.uncertainty.reason_code,
            )
        )
        return draft


def _since(started: float) -> float:
    return (time.perf_counter() - started) * 1000.0


# ----- builders -------------------------------------------------------------------------


@dataclass
class ProviderSet:
    mode: str
    settings: Settings
    vision_pipeline: Any
    detector: Stage
    ocr: Stage
    embedding: Stage
    vlms: list[Stage]
    stt: Stage
    tts: Stage
    memory_backend: str
    memory_factory: Any  # () -> (VisualMemory, cleanup callable)
    cleanup: list[Any] = field(default_factory=list)
    # Ephemeral RGB previews for image-based VLMs (local_smol); None otherwise.
    vlm_image_cache: Any | None = None

    def stages(self) -> list[Stage]:
        return [self.detector, self.ocr, self.embedding, *self.vlms, self.stt, self.tts]

    def close(self) -> None:
        for fn in self.cleanup:
            try:
                fn()
            except Exception:  # noqa: BLE001 - best-effort teardown
                pass


def _in_memory_factory():
    from app.services.memory.visual_memory import InMemoryVisualMemory

    return InMemoryVisualMemory(max_frames_per_session=10_000), (lambda: None)


def build_mock() -> ProviderSet:
    from app.services.vision.decoder import PillowDecoder, frame_quality
    from app.services.vision.pipeline import VisionPipeline
    from app.services.vlm.grounded_provider import GroundedTemplateProvider
    from app.services.vlm.mock_provider import MockVlmProvider

    settings = Settings(_env_file=None)
    detector, ocr, embedder = MockDetector(), MockOcr(), ThumbnailEmbedder()
    pipeline = VisionPipeline(
        detector=detector,
        ocr=ocr,
        embedder=embedder,
        embedding_dimensions=embedder.dimensions,
        decoder=PillowDecoder(),
        quality_fn=frame_quality,
    )
    return ProviderSet(
        mode="mock",
        settings=settings,
        vision_pipeline=pipeline,
        detector=Stage("detection", detector, detector.name, "mock", note=MOCK_LABEL),
        ocr=Stage("ocr", ocr, ocr.name, "mock", note=MOCK_LABEL),
        embedding=Stage(
            "embedding", embedder, embedder.name, embedder.model_version,
            note="13x13 RGB thumbnail baseline, not CLIP",
        ),
        vlms=[
            Stage("vlm", MockVlmProvider(), "mock", "rule-based", note="rule-based mock, not a model"),
            Stage("vlm", GroundedTemplateProvider(), "grounded", "templates", note="evidence templates, not a model"),
        ],
        stt=Stage("stt", MockStt(), "mock-stt", "mock", note=MOCK_LABEL),
        tts=Stage("tts", MockTts(), "mock-tts", "mock", note=MOCK_LABEL),
        memory_backend="in-memory (default backend)",
        memory_factory=_in_memory_factory,
    )


def _vision_stage(key: str, env_var: str, status, provider) -> Stage:
    if status.state == "ready" and provider is not None:
        return Stage(
            key, provider, getattr(provider, "name", status.configured), status.model_version,
            quantization=getattr(provider, "quantization", None),
        )
    if status.state == "not_configured":
        reason = f"not configured ({env_var}={status.configured})"
    else:
        reason = f"{status.state}: {status.reason or 'unknown'}"
    return Stage(key, None, status.configured, reason=reason)


def build_real() -> ProviderSet:
    from app.core.exceptions import AppError
    from app.services.speech.runtime import SpeechRuntime
    from app.services.vision.factory import VisionRuntime
    from app.services.vlm.factory import create_vlm_provider

    settings = Settings()
    cleanup: list[Any] = []

    runtime = VisionRuntime(settings)
    cleanup.append(runtime.shutdown)
    pipeline = runtime.pipeline()
    status = runtime.status()
    detector = _vision_stage("detection", "VISION_DETECTOR", status["detector"], pipeline.detector)
    ocr = _vision_stage("ocr", "VISION_OCR", status["ocr"], pipeline.ocr)
    embedding = _vision_stage("embedding", "EMBEDDING_PROVIDER", status["embedding"], pipeline.embedder)
    if status["decoder"].state != "ready":
        pipeline = None

    vlm_key = settings.vlm_provider.strip().lower()
    vlm_image_cache = None
    if vlm_key == "mock":
        vlm = Stage("vlm", None, "mock", reason="VLM_PROVIDER=mock (no real answer model configured)")
    else:
        try:
            if vlm_key in ("local_smol", "local_qwen"):
                from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache

                # Same wiring as app.main: the image VLM reads previews from this cache.
                vlm_image_cache = EphemeralVlmFrameCache()
            provider = create_vlm_provider(settings, image_cache=vlm_image_cache)
            if hasattr(provider, "close"):
                cleanup.append(provider.close)
            model = {
                "local_llm": settings.local_llm_model or None,
                "local_smol": _basename(settings.smol_vlm_model_path),
                "local_qwen": _basename(settings.qwen_vl_model_path),
            }.get(vlm_key)
            note = "evidence templates, not a model" if vlm_key == "grounded" else None
            vlm = Stage(
                "vlm", provider, vlm_key, model,
                quantization=getattr(provider, "quantization", None), note=note,
            )
        except AppError as exc:
            vlm = Stage("vlm", None, vlm_key, reason=f"unavailable: {exc}")

    speech = SpeechRuntime(settings)
    stt_p, tts_p = speech.providers()
    sstatus = speech.status()

    def speech_stage(key: str, provider, comp, model=None, quant=None) -> Stage:
        if provider is not None:
            return Stage(key, provider, getattr(provider, "name", comp.configured), model, quant)
        reason = (
            f"not configured ({key.upper()}_PROVIDER={comp.configured})"
            if comp.state == "not_configured"
            else f"{comp.state}: {comp.reason or 'unknown'}"
        )
        return Stage(key, None, comp.configured, reason=reason)

    stt = speech_stage(
        "stt", stt_p, sstatus["stt"],
        model=f"whisper-{settings.stt_model_size}" if stt_p else None,
        quant=settings.stt_compute_type if stt_p else None,
    )
    tts = speech_stage(
        "tts", tts_p, sstatus["tts"],
        model=_basename(settings.piper_voice_en) if tts_p else None,
    )

    memory_backend = "in-memory (default backend)"
    memory_factory = _in_memory_factory
    if settings.visual_memory_backend.strip().lower() == "postgres" and settings.database_url.strip():
        memory_backend = "postgresql (VISUAL_MEMORY_BACKEND=postgres)"

        def memory_factory():  # noqa: F811 - deliberate override
            from app.services.memory.factory import create_postgres_visual_memory

            memory, conn = create_postgres_visual_memory(settings)
            return memory, getattr(conn, "close", lambda: None)

    return ProviderSet(
        mode="real",
        settings=settings,
        vision_pipeline=pipeline,
        detector=detector,
        ocr=ocr,
        embedding=embedding,
        vlms=[vlm],
        stt=stt,
        tts=tts,
        memory_backend=memory_backend,
        memory_factory=memory_factory,
        cleanup=cleanup,
        vlm_image_cache=vlm_image_cache,
    )


def _basename(path: str) -> str | None:
    """File/dir name only: never record full local paths in reports."""
    from pathlib import Path

    return Path(path).name if path and path.strip() else None
