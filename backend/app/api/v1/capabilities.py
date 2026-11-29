"""GET /api/v1/capabilities — what this backend can actually do right now.

Public and read-only, like /health. Reports configuration STATES only: never
model paths, file names, URLs, keys or session data. Clients use it to avoid
promising features that are not running (e.g. "object detection unavailable").
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.api.deps import get_frame_ingestion_optional, get_room_controller, get_speech_runtime_optional
from app.api.deps import get_vlm_provider_optional
from app.config import Settings, get_settings
from app.services.questions.answer_language_policy import (
    answer_language_certification,
    supported_answer_languages,
)
from app.services.speech.piper_readiness import assess_piper
from app.services.vision.embeddings import validate_embedding_config
from app.services.vlm.factory import effective_vlm_provider_key

router = APIRouter(tags=["health"])


class ComponentState(BaseModel):
    provider: str
    state: str  # not_configured | not_loaded | loading | ready | unavailable
    reason: str | None = None


class CapabilitiesResponse(BaseModel):
    frame_ingestion_enabled: bool
    voice_questions_enabled: bool = False
    media_streaming_enabled: bool
    proactive_alerts_enabled: bool = False
    private_image_storage_enabled: bool = False
    storage_metrics: dict | None = None
    answer_provider: str
    vision_language_model: ComponentState | None = None
    generation_worker_busy: bool = False
    generative_scene_config: dict[str, bool] | None = None
    answer_languages: list[str]
    answer_language_certification: dict[str, str]
    ocr_languages: list[str]
    decoder: ComponentState
    object_detection: ComponentState
    ocr: ComponentState
    image_embeddings: ComponentState
    speech_to_text: ComponentState
    text_to_speech: ComponentState
    # Counts only: never room names. room_control "none" = no server calls.
    livekit: dict | None = None
    # Aggregates only (counts, ms); present when frame ingestion is enabled.
    vision_metrics: dict | None = None
    # Piper Arabic demo gating (Task 34); null when TTS is not Piper.
    text_to_speech_arabic: dict | None = None
    note: str = (
        "States describe configuration and model loading only. 'ready' does not "
        "mean recognition quality has been evaluated."
    )


def _static(provider: str) -> ComponentState:
    return ComponentState(provider=provider, state="not_configured" if provider == "none" else "not_loaded")


@router.get("/capabilities", response_model=CapabilitiesResponse, summary="Available AI capabilities")
def get_capabilities(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    ingestion: Annotated[object | None, Depends(get_frame_ingestion_optional)] = None,
    speech: Annotated[object | None, Depends(get_speech_runtime_optional)] = None,
) -> CapabilitiesResponse:
    stt = _static(settings.stt_provider)
    tts = _static(settings.tts_provider)
    if speech is not None:
        st = speech.status()
        stt = ComponentState(provider=st["stt"].configured, state=st["stt"].state, reason=st["stt"].reason)
        tts = ComponentState(provider=st["tts"].configured, state=st["tts"].state, reason=st["tts"].reason)
    decoder = ComponentState(provider="pillow", state="not_loaded")
    detector = _static(settings.vision_detector)
    ocr = _static(settings.vision_ocr)
    embeddings = _static(settings.embedding_provider)
    if validate_embedding_config(settings):
        embeddings = ComponentState(
            provider=settings.embedding_provider,
            state="unavailable",
            reason="misconfigured",
        )
    if ingestion is not None:
        status = ingestion.runtime_status()
        if status:
            decoder = ComponentState(provider=status["decoder"].configured, state=status["decoder"].state,
                                     reason=status["decoder"].reason)
            detector = ComponentState(provider=status["detector"].configured, state=status["detector"].state,
                                      reason=status["detector"].reason)
            ocr = ComponentState(provider=status["ocr"].configured, state=status["ocr"].state,
                                 reason=status["ocr"].reason)
            emb = status.get("embedding")
            if emb is not None:
                embeddings = ComponentState(provider=emb.configured, state=emb.state, reason=emb.reason)
    piper = assess_piper(settings)
    provider = get_vlm_provider_optional()
    readiness = (provider.readiness() if effective_vlm_provider_key(settings) == "local_smol"
                 and getattr(provider, "provider_name", None) == "local_smol"
                 and callable(getattr(provider, "readiness", None)) else None)
    vlm_state = None
    if effective_vlm_provider_key(settings) == "local_smol":
        vlm_state = (ComponentState(**{k: readiness[k] for k in ("provider", "state", "reason")})
                     if readiness else ComponentState(provider="local_smol", state="not_loaded",
                                                     reason="runtime_not_initialized"))
    tts_ar = (
        {
            "demo_status": piper.arabic_demo_status,
            "english_configured": piper.english_configured,
            "arabic_configured": piper.arabic_configured,
            "checklist": list(piper.checklist),
        }
        if piper is not None
        else None
    )
    return CapabilitiesResponse(
        frame_ingestion_enabled=settings.frame_ingestion_enabled,
        media_streaming_enabled=settings.media_streaming_enabled,
        proactive_alerts_enabled=settings.proactive_alerts_enabled,
        private_image_storage_enabled=(
            settings.private_image_storage_enabled
            and getattr(request.app.state, "private_images", None) is not None
        ),
        storage_metrics=_storage_metrics(request),
        answer_provider=effective_vlm_provider_key(settings),
        vision_language_model=vlm_state,
        generation_worker_busy=bool(readiness and readiness["worker_busy"]),
        generative_scene_config={
            "selective_scenes": settings.smol_vlm_selective_scenes_enabled,
            "historical_scenes": settings.smol_vlm_historical_scenes_enabled,
            "scoped_four_threads": settings.smol_vlm_four_thread_scope_enabled,
        },
        answer_languages=sorted(supported_answer_languages(settings)),
        answer_language_certification=answer_language_certification(settings),
        ocr_languages=sorted(
            {settings.vision_ocr_language}
            | ({"ar" if settings.vision_ocr_language == "en" else "en"}
               if settings.vision_ocr_secondary_rec_model_dir.strip() else set())
        ),
        decoder=decoder,
        object_detection=detector,
        ocr=ocr,
        image_embeddings=embeddings,
        voice_questions_enabled=settings.voice_questions_enabled,
        speech_to_text=stt,
        text_to_speech=tts,
        text_to_speech_arabic=tts_ar,
        vision_metrics=ingestion.metrics() if ingestion is not None and hasattr(ingestion, "metrics") else None,
        livekit=_livekit_status(settings, request),
    )


def _storage_metrics(request: Request) -> dict:
    result = {}
    for label, attribute in (("cleanup", "visual_memory_cleanup"), ("images", "private_images")):
        service = getattr(request.app.state, attribute, None)
        metrics = getattr(service, "metrics", None)
        if callable(metrics):
            result[label] = metrics()
    return result


def _livekit_status(settings: Settings, request: Request) -> dict:
    status: dict = {"room_control": settings.livekit_room_control, "configured": bool(settings.livekit_url)}
    runtime = getattr(request.app.state, "livekit_media_runtime", None)
    if runtime is not None:
        status["sampler"] = asdict(runtime.sampler.metrics)
        active = runtime.consumer.active
        source_metrics = getattr(active.source, "metrics", None) if active is not None else None
        status["video_source"] = source_metrics() if callable(source_metrics) else None
        worker = getattr(request.app.state, "frame_ingest_worker", None)
        if worker is not None:
            status["ingest_worker"] = {**asdict(worker.stats), "running": worker.running}
    try:
        rooms = get_room_controller()
    except RuntimeError:
        return status
    if hasattr(rooms, "pending_count"):
        status["pending_closures"] = rooms.pending_count
        status["pending_failure_kinds"] = rooms.pending_failure_kinds()
    return status
