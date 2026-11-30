"""FastAPI dependencies (store, VLM, services)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from app.config import Settings, get_settings
from app.services.livekit.room_control import RoomController
from app.services.memory.visual_memory import VisualMemory
from app.services.questions.question_service import QuestionService
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import SessionRegistry
from app.services.storage.memory_store import SessionStore
from app.services.vlm.factory import create_vlm_provider, effective_vlm_provider_key
from app.services.vlm.protocol import VlmProvider

_STORE: MemoryStore | None = None
_VLM_PROVIDER: VlmProvider | None = None
_REGISTRY: SessionRegistry | None = None
_SESSION_RATE_LIMITER: SlidingWindowRateLimiter | None = None
_ROOM_CONTROLLER: RoomController | None = None
_VISUAL_MEMORY: VisualMemory | None = None
_SEMANTIC_SEARCH_LIMITER: SlidingWindowRateLimiter | None = None


def init_semantic_search_rate_limiter(limiter: SlidingWindowRateLimiter | None) -> None:
    global _SEMANTIC_SEARCH_LIMITER
    _SEMANTIC_SEARCH_LIMITER = limiter


def get_semantic_search_rate_limiter() -> SlidingWindowRateLimiter:
    if _SEMANTIC_SEARCH_LIMITER is None:
        raise RuntimeError("Semantic search rate limiter is not initialized")
    return _SEMANTIC_SEARCH_LIMITER


def init_visual_memory(memory: VisualMemory | None) -> None:
    """Bind (or clear) the app-scoped visual memory (called from lifespan)."""
    global _VISUAL_MEMORY
    _VISUAL_MEMORY = memory


def get_visual_memory_optional() -> VisualMemory | None:
    return _VISUAL_MEMORY


_SPEECH_RUNTIME: object | None = None


def init_speech_runtime(runtime: object | None) -> None:
    global _SPEECH_RUNTIME
    _SPEECH_RUNTIME = runtime


def get_speech_runtime_optional() -> object | None:
    return _SPEECH_RUNTIME


def get_speech_runtime():
    if _SPEECH_RUNTIME is None:
        raise RuntimeError("Speech runtime is not initialized")
    return _SPEECH_RUNTIME


def get_visual_memory() -> VisualMemory:
    if _VISUAL_MEMORY is None:
        raise RuntimeError("Visual memory is not initialized")
    return _VISUAL_MEMORY


# Set only when FRAME_INGESTION_ENABLED=true (typed loosely to avoid importing vision here).
_FRAME_INGESTION: object | None = None


def init_frame_ingestion(service: object | None) -> None:
    """Bind (or clear) the frame-ingestion service (called from lifespan)."""
    global _FRAME_INGESTION
    _FRAME_INGESTION = service


def get_frame_ingestion_optional() -> object | None:
    """The ingestion service, or None when ingestion is disabled."""
    return _FRAME_INGESTION


def get_frame_ingestion():
    if _FRAME_INGESTION is None:
        raise RuntimeError("Frame ingestion is not initialized")
    return _FRAME_INGESTION


# Bonus B-01: set only when PROACTIVE_ALERTS_ENABLED=true.
_ALERT_SERVICE: object | None = None


def init_alert_service(service: object | None) -> None:
    global _ALERT_SERVICE
    _ALERT_SERVICE = service


def get_alert_service_optional() -> object | None:
    return _ALERT_SERVICE


def get_alert_service():
    if _ALERT_SERVICE is None:
        raise RuntimeError("Proactive alerts are not initialized")
    return _ALERT_SERVICE


_RTC_COORDINATOR: object | None = None


def init_livekit_rtc_coordinator(coordinator: object | None) -> None:
    global _RTC_COORDINATOR
    _RTC_COORDINATOR = coordinator


def get_livekit_rtc_coordinator_optional() -> object | None:
    return _RTC_COORDINATOR


def init_app_store(store: SessionStore) -> None:
    """Bind the application-scoped MemoryStore (called from lifespan)."""
    global _STORE
    _STORE = store


def init_session_registry(registry: SessionRegistry) -> None:
    """Bind the application-scoped SessionRegistry (called from lifespan)."""
    global _REGISTRY
    _REGISTRY = registry


def get_session_registry() -> SessionRegistry:
    if _REGISTRY is None:
        raise RuntimeError("SessionRegistry is not initialized")
    return _REGISTRY


def init_session_rate_limiter(limiter: SlidingWindowRateLimiter) -> None:
    """Bind the application-scoped POST /sessions rate limiter (called from lifespan)."""
    global _SESSION_RATE_LIMITER
    _SESSION_RATE_LIMITER = limiter


def get_session_rate_limiter() -> SlidingWindowRateLimiter:
    if _SESSION_RATE_LIMITER is None:
        raise RuntimeError("Session rate limiter is not initialized")
    return _SESSION_RATE_LIMITER


_TOKEN_RATE_LIMITER: SlidingWindowRateLimiter | None = None


def init_token_rate_limiter(limiter: SlidingWindowRateLimiter | None) -> None:
    global _TOKEN_RATE_LIMITER
    _TOKEN_RATE_LIMITER = limiter


def get_token_rate_limiter() -> SlidingWindowRateLimiter | None:
    return _TOKEN_RATE_LIMITER


def init_room_controller(controller: RoomController) -> None:
    """Bind the application-scoped LiveKit room controller (called from lifespan)."""
    global _ROOM_CONTROLLER
    _ROOM_CONTROLLER = controller


def get_room_controller() -> RoomController:
    if _ROOM_CONTROLLER is None:
        raise RuntimeError("Room controller is not initialized")
    return _ROOM_CONTROLLER


def get_memory_store() -> SessionStore:
    if _STORE is None:
        raise RuntimeError("MemoryStore is not initialized")
    return _STORE


def init_vlm_provider(provider: VlmProvider | None) -> None:
    global _VLM_PROVIDER
    if _VLM_PROVIDER is not None and hasattr(_VLM_PROVIDER, "close"):
        try:
            _VLM_PROVIDER.close()
        except Exception:  # noqa: BLE001
            pass
    _VLM_PROVIDER = provider


def get_vlm_provider_optional():
    """Inspect the existing runtime without creating or loading a model."""
    return _VLM_PROVIDER


def get_vlm_provider(settings: Annotated[Settings, Depends(get_settings)]) -> VlmProvider:
    global _VLM_PROVIDER
    desired = effective_vlm_provider_key(settings)
    current = getattr(_VLM_PROVIDER, "provider_name", None) if _VLM_PROVIDER is not None else None
    if _VLM_PROVIDER is None:
        _VLM_PROVIDER = create_vlm_provider(settings)
        return _VLM_PROVIDER
    if current != desired:
        # Lifespan initializes local_smol with a shared image cache; tests may swap other providers.
        if current == "local_smol" and desired == "local_smol":
            return _VLM_PROVIDER
        if hasattr(_VLM_PROVIDER, "close"):
            try:
                _VLM_PROVIDER.close()
            except Exception:  # noqa: BLE001
                pass
        _VLM_PROVIDER = create_vlm_provider(settings)
    return _VLM_PROVIDER


def get_question_service(
    store: Annotated[SessionStore, Depends(get_memory_store)],
    vlm: Annotated[VlmProvider, Depends(get_vlm_provider)],
    settings: Annotated[Settings, Depends(get_settings)],
    memory: Annotated[VisualMemory | None, Depends(get_visual_memory_optional)] = None,
    ingestion: Annotated[object | None, Depends(get_frame_ingestion_optional)] = None,
    registry: Annotated[SessionRegistry, Depends(get_session_registry)] = None,
    request: Request = None,
) -> QuestionService:
    prepare = getattr(ingestion, "read_latest_text", None)
    analyze = getattr(ingestion, "analyze_latest_appearance", None)
    wait = getattr(ingestion, "wait_for_current_frame", None)
    current = getattr(ingestion, "current_frames", None)
    authorize_images = None
    images = None
    if (request is not None and registry is not None
            and settings.session_auth_mode == "enforced" and settings.private_image_storage_enabled):
        images = getattr(request.app.state, "private_images", None)

        def authorize_images(session_id):
            from app.api.auth import _authenticate, authorize_session
            authorize_session(_authenticate(request, registry), session_id, ("owner",))

    return QuestionService(
        store=store,
        vlm=vlm,
        settings=settings,
        visual_memory=memory,
        historical_images=images,
        authorize_historical_images=authorize_images,
        prepare_current_text=prepare if callable(prepare) else None,
        analyze_current_frame=analyze if callable(analyze) else None,
        wait_for_current_frame=wait if callable(wait) else None,
        current_frames=current if callable(current) else None,
        filter_current_scene=getattr(ingestion, "filter_current_scene", None),
        diagnostics=getattr(ingestion, "question_diagnostics", None),
        door_assessment=getattr(ingestion, "door_assessment", None),
        recent_door_frames=getattr(ingestion, "recent_door_frames", None),
    )


def reset_dependency_caches_for_tests() -> None:
    """Clear settings cache and VLM singleton between tests."""
    get_settings.cache_clear()
    init_vlm_provider(None)
    init_livekit_rtc_coordinator(None)
