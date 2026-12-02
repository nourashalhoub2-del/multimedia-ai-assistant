"""Environment-based application settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]
_LOCAL_ENVIRONMENTS = frozenset({"development", "test"})
LEGACY_AUTH_ACK_VALUE = "local-development-only-no-auth"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Later files override earlier ones; untracked .env must win over the template.
        env_file=(_REPO_ROOT / ".env.example", _REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="multimedia-ai-assistant-api", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    app_debug: bool = Field(default=True, alias="APP_DEBUG")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    private_image_storage_enabled: bool = Field(default=False, alias="PRIVATE_IMAGE_STORAGE_ENABLED")

    cors_origins: str = Field(
        default="http://localhost:5173,http://localhost:8081",
        alias="CORS_ORIGINS",
    )

    vlm_provider: str = Field(default="mock", alias="VLM_PROVIDER")
    vlm_timeout_seconds: int = Field(default=30, alias="VLM_TIMEOUT_SECONDS")
    # VLM_PROVIDER=local_llm only: OpenAI-compatible server on loopback/LAN (no cloud).
    local_llm_url: str = Field(default="", alias="LOCAL_LLM_URL")
    local_llm_model: str = Field(default="", alias="LOCAL_LLM_MODEL")
    # VLM_PROVIDER=local_smol (Task 42): local SmolVLM-256M weights; never auto-downloaded.
    smol_vlm_model_path: str = Field(default="", alias="SMOL_VLM_MODEL_PATH")
    smol_vlm_max_new_tokens: int = Field(default=96, alias="SMOL_VLM_MAX_NEW_TOKENS", ge=16, le=256)
    smol_vlm_four_thread_scope_enabled: bool = Field(default=False, alias="SMOL_VLM_FOUR_THREAD_SCOPE_ENABLED")
    smol_vlm_selective_scenes_enabled: bool = Field(default=False, alias="SMOL_VLM_SELECTIVE_SCENES_ENABLED")
    smol_vlm_historical_scenes_enabled: bool = Field(
        default=False, alias="SMOL_VLM_HISTORICAL_SCENES_ENABLED"
    )
    mock_ocr_confidence_threshold: float = Field(
        default=0.75,
        alias="MOCK_OCR_CONFIDENCE_THRESHOLD",
    )
    mock_detection_confidence_threshold: float = Field(
        default=0.60,
        alias="MOCK_DETECTION_CONFIDENCE_THRESHOLD",
    )

    livekit_api_key: str = Field(default="", alias="LIVEKIT_API_KEY")
    livekit_api_secret: str = Field(default="", alias="LIVEKIT_API_SECRET")
    livekit_url: str = Field(default="", alias="LIVEKIT_URL")
    livekit_token_ttl_seconds: int = Field(
        default=3600,
        alias="LIVEKIT_TOKEN_TTL_SECONDS",
        ge=60,
        le=86400,
    )

    # Session-bound authentication (docs/session-auth-contract.md).
    # "enforced": every session-scoped route requires a session bearer credential.
    # "legacy": unauthenticated v0.1 behaviour is still accepted; development/test only.
    session_auth_mode: Literal["enforced", "legacy"] = Field(
        default="enforced",
        alias="SESSION_AUTH_MODE",
    )
    session_ttl_seconds: int = Field(
        default=7200,
        alias="SESSION_TTL_SECONDS",
        ge=300,
        le=86400,
    )
    viewer_grant_ttl_seconds: int = Field(
        default=3600,
        alias="VIEWER_GRANT_TTL_SECONDS",
        ge=60,
        le=86400,
    )
    # "memory" is the only implemented backend. "postgres" is refused at startup
    # until the PostgreSQL registry is approved, implemented and verified.
    session_registry_backend: Literal["memory", "postgres"] = Field(
        default="memory",
        alias="SESSION_REGISTRY_BACKEND",
    )
    session_store_backend: Literal["memory", "postgres"] = Field(
        default="memory",
        alias="SESSION_STORE_BACKEND",
    )
    # Abuse protection for unauthenticated POST /sessions (provisional defaults,
    # pending team approval: docs/session-auth-contract.md D8).
    session_create_rate_limit: int = Field(
        default=10,
        alias="SESSION_CREATE_RATE_LIMIT",
        ge=1,
        le=1000,
    )
    session_create_rate_window_seconds: int = Field(
        default=60,
        alias="SESSION_CREATE_RATE_WINDOW_SECONDS",
        ge=1,
        le=3600,
    )
    max_active_sessions: int = Field(
        default=500,
        alias="MAX_ACTIVE_SESSIONS",
        ge=1,
        le=100_000,
    )
    # Hard bound on all stored sessions (active + ended/expired awaiting cleanup).
    # When reached, inactive sessions are evicted early; must be >= MAX_ACTIVE_SESSIONS.
    max_stored_sessions: int = Field(
        default=5_000,
        alias="MAX_STORED_SESSIONS",
        ge=1,
        le=1_000_000,
    )
    max_audit_events: int = Field(
        default=10_000,
        alias="MAX_AUDIT_EVENTS",
        ge=100,
        le=1_000_000,
    )
    # Automatic expiration cleanup of in-memory session METADATA only (never media,
    # frames or history). The retention value is a provisional in-memory default,
    # not an approved durable retention period (plan R1 remains pending).
    session_cleanup_enabled: bool = Field(default=True, alias="SESSION_CLEANUP_ENABLED")
    session_cleanup_interval_seconds: int = Field(
        default=300,
        alias="SESSION_CLEANUP_INTERVAL_SECONDS",
        ge=10,
        le=3600,
    )
    session_cleanup_batch_limit: int = Field(
        default=500,
        alias="SESSION_CLEANUP_BATCH_LIMIT",
        ge=1,
        le=10_000,
    )
    session_metadata_retention_seconds: int = Field(
        default=3600,
        alias="SESSION_METADATA_RETENTION_SECONDS",
        ge=0,
        le=604_800,
    )
    max_viewer_grants_per_session: int = Field(
        default=3,
        alias="MAX_VIEWER_GRANTS_PER_SESSION",
        ge=0,
        le=20,
    )

    # Second, deliberate step required for legacy mode. Intentionally absent from
    # .env.example so copying the example file can never enable legacy mode.
    session_auth_legacy_ack: str = Field(default="", alias="SESSION_AUTH_LEGACY_ACK")

    # Real media streaming (LiveKit token issuance) gate. Off by default and only
    # permitted in development/test until consent-withdrawal enforcement (server-side
    # participant removal) and retention requirements are approved and implemented.
    media_streaming_enabled: bool = Field(default=False, alias="MEDIA_STREAMING_ENABLED")

    # Server-side LiveKit room control (D6). "none" = no network calls (default).
    # "livekit" = real controller, NOT verified against a real server; refused
    # outside development/test until it is.
    livekit_room_control: Literal["none", "livekit"] = Field(
        default="none",
        alias="LIVEKIT_ROOM_CONTROL",
    )
    livekit_room_control_timeout_seconds: float = Field(
        default=5.0,
        alias="LIVEKIT_ROOM_CONTROL_TIMEOUT_SECONDS",
        ge=0.5,
        le=30.0,
    )
    livekit_room_control_retry_interval_seconds: int = Field(
        default=30,
        alias="LIVEKIT_ROOM_CONTROL_RETRY_INTERVAL_SECONDS",
        ge=5,
        le=600,
    )
    livekit_room_control_max_pending: int = Field(
        default=1000,
        alias="LIVEKIT_ROOM_CONTROL_MAX_PENDING",
        ge=10,
        le=100_000,
    )

    # Delete derived visual evidence (labels/OCR/provenance) when camera consent is
    # withdrawn. Q&A history is unaffected (D9). Privacy-first default.
    purge_evidence_on_camera_withdrawal: bool = Field(
        default=True, alias="PURGE_EVIDENCE_ON_CAMERA_WITHDRAWAL"
    )
    # ----- Voice questions (speech in/out). Disabled; not mounted unless enabled. -----
    voice_questions_enabled: bool = Field(default=False, alias="VOICE_QUESTIONS_ENABLED")
    speech_language_debug: bool = Field(default=False, alias="SPEECH_LANGUAGE_DEBUG")
    stt_provider: Literal["none", "faster_whisper"] = Field(default="none", alias="STT_PROVIDER")
    stt_model_dir: str = Field(default="", alias="STT_MODEL_DIR")
    stt_model_size: Literal["tiny", "base", "small"] = Field(default="tiny", alias="STT_MODEL_SIZE")
    stt_device: Literal["cpu", "cuda"] = Field(default="cpu", alias="STT_DEVICE")
    stt_compute_type: str = Field(default="int8", alias="STT_COMPUTE_TYPE")
    stt_wer_log_path: str = Field(default="", alias="STT_WER_LOG_PATH")
    stt_timeout_seconds: float = Field(default=15.0, alias="STT_TIMEOUT_SECONDS", ge=1.0, le=120.0)
    tts_provider: Literal["none", "piper"] = Field(default="none", alias="TTS_PROVIDER")
    piper_executable: str = Field(default="", alias="PIPER_EXECUTABLE")
    piper_voice_en: str = Field(default="", alias="PIPER_VOICE_EN")
    piper_voice_ar: str = Field(default="", alias="PIPER_VOICE_AR")
    # Team sets true only after MOS/listening checklist for Arabic Piper voice (Task 34).
    piper_ar_voice_certified: bool = Field(default=False, alias="PIPER_AR_VOICE_CERTIFIED")
    # Task 54: Arabic *answer* generation; independent of STT/TTS and VLM_PROVIDER.
    arabic_answer_certified: bool = Field(default=False, alias="ARABIC_ANSWER_CERTIFIED")
    arabic_answer_draft_enabled: bool = Field(default=False, alias="ARABIC_ANSWER_DRAFT_ENABLED")
    piper_ar_license_acknowledged: bool = Field(default=False, alias="PIPER_AR_LICENSE_ACK")
    tts_timeout_seconds: float = Field(default=10.0, alias="TTS_TIMEOUT_SECONDS", ge=1.0, le=120.0)
    voice_max_concurrent: int = Field(default=1, alias="VOICE_MAX_CONCURRENT", ge=1, le=8)
    voice_rate_limit_per_minute: int = Field(default=10, alias="VOICE_RATE_LIMIT_PER_MINUTE", ge=1, le=120)

    # Per-session LiveKit token issuance limit (each token may create a room server-side).
    livekit_token_rate_limit_per_minute: int = Field(
        default=20, alias="LIVEKIT_TOKEN_RATE_LIMIT_PER_MINUTE", ge=1, le=600
    )
    # Task 27: server-side frame sampler (in-process; RTC subscribe optional / blocked without ``livekit`` pkg).
    livekit_frame_sampler_enabled: bool = Field(default=False, alias="LIVEKIT_FRAME_SAMPLER_ENABLED")
    livekit_room_not_found_max_retries: int = Field(
        default=3, alias="LIVEKIT_ROOM_NOT_FOUND_MAX_RETRIES", ge=1, le=20
    )
    livekit_sample_interval_ms: int = Field(
        default=1000, alias="LIVEKIT_SAMPLE_INTERVAL_MS", ge=1000, le=60_000
    )
    livekit_sample_queue_max: int = Field(default=1, alias="LIVEKIT_SAMPLE_QUEUE_MAX", ge=1, le=32)
    livekit_ocr_interval_ms: int = Field(
        default=5000, alias="LIVEKIT_OCR_INTERVAL_MS", ge=1000, le=60_000
    )
    # Redact session IDs, query values and credentials from access/app logs.
    access_log_redaction: bool = Field(default=True, alias="ACCESS_LOG_REDACTION")

    # ----- Controlled frame ingestion (proposal D12-B, docs/frame-ingestion-contract.md) -----
    # Off by default. When off, POST /sessions/{id}/frames is NOT MOUNTED at all.
    # Refused outside development/test until the team approves D12.
    frame_ingestion_enabled: bool = Field(default=False, alias="FRAME_INGESTION_ENABLED")
    # Bonus 2: CLAHE+gamma / unsharp on flagged (dark, low-contrast, blurry) frames before
    # OCR/detection. Off by default; the original frame is kept for everything else.
    image_enhancement_enabled: bool = Field(default=False, alias="IMAGE_ENHANCEMENT_ENABLED")
    # Internal worker route POST /api/v1/frames/process (Task 26); not a public upload path.
    internal_frame_process_enabled: bool = Field(default=False, alias="INTERNAL_FRAME_PROCESS_ENABLED")
    internal_api_key: str = Field(default="", alias="INTERNAL_API_KEY")
    frame_max_bytes: int = Field(default=2 * 1024 * 1024, alias="FRAME_MAX_BYTES", ge=1024, le=4 * 1024 * 1024)
    frame_max_dimension: int = Field(default=4096, alias="FRAME_MAX_DIMENSION", ge=64, le=4096)
    # Sampling: minimum spacing between accepted frames of one session.
    frame_min_interval_ms: int = Field(default=1000, alias="FRAME_MIN_INTERVAL_MS", ge=100, le=60_000)
    frame_rate_limit_per_minute: int = Field(default=30, alias="FRAME_RATE_LIMIT_PER_MINUTE", ge=1, le=600)
    semantic_search_rate_limit_per_minute: int = Field(
        default=20, alias="SEMANTIC_SEARCH_RATE_LIMIT_PER_MINUTE", ge=1, le=120
    )
    # Backpressure: frames processed concurrently across ALL sessions.
    frame_max_concurrent: int = Field(default=2, alias="FRAME_MAX_CONCURRENT", ge=1, le=32)
    # Task 38: asyncio queue worker for ingest jobs (non-blocking API/sampler handoff).
    frame_ingest_worker_enabled: bool = Field(default=True, alias="FRAME_INGEST_WORKER_ENABLED")
    frame_ingest_queue_max: int = Field(default=32, alias="FRAME_INGEST_QUEUE_MAX", ge=1, le=256)
    frame_max_age_seconds: int = Field(default=30, alias="FRAME_MAX_AGE_SECONDS", ge=1, le=300)
    frame_max_stored_per_session: int = Field(default=200, alias="FRAME_MAX_STORED_PER_SESSION", ge=1, le=5000)
    # ----- Bonus B-01 proactive change alerts (PROPOSED; off by default) -----
    # When off, GET /sessions/{id}/alerts and PUT .../alerts/preferences are NOT MOUNTED.
    proactive_alerts_enabled: bool = Field(default=False, alias="PROACTIVE_ALERTS_ENABLED")
    # Conservative large-in-view warnings; no distance estimation. Local opt-in.
    alert_proximity_only: bool = Field(default=False, alias="ALERT_PROXIMITY_ONLY")
    alert_min_confidence: float = Field(default=0.6, alias="ALERT_MIN_CONFIDENCE", ge=0.0, le=1.0)
    # Evidence between this and ALERT_MIN_CONFIDENCE is reported as "Possibly ..."; below is ignored.
    alert_possible_min_confidence: float = Field(
        default=0.35, alias="ALERT_POSSIBLE_MIN_CONFIDENCE", ge=0.0, le=1.0
    )
    alert_cooldown_seconds: float = Field(default=20.0, alias="ALERT_COOLDOWN_SECONDS", ge=20.0, le=600.0)
    alert_scene_change_threshold: float = Field(
        default=0.35, alias="ALERT_SCENE_CHANGE_THRESHOLD", gt=0.0, le=1.0
    )
    alert_closed_door_min_probability: float = Field(
        default=0.32, alias="ALERT_CLOSED_DOOR_MIN_PROBABILITY", ge=0.0, le=1.0
    )
    alert_closed_door_min_margin: float = Field(
        default=-0.02, alias="ALERT_CLOSED_DOOR_MIN_MARGIN", ge=-2.0, le=2.0
    )
    # Retained for configuration compatibility; ALERT_DOOR_MIN_CONFIDENCE now
    # controls both detector door labels in the application alert policy.
    alert_detector_closed_door_min_confidence: float = Field(
        default=0.5, alias="ALERT_DETECTOR_CLOSED_DOOR_MIN_CONFIDENCE", ge=0.0, le=1.0
    )
    alert_door_min_confidence: float = Field(default=0.35, alias="ALERT_DOOR_MIN_CONFIDENCE", ge=0.0, le=1.0)
    alert_wall_min_area: float = Field(default=0.40, alias="ALERT_WALL_MIN_AREA", ge=0.0, le=1.0)
    alert_wall_min_confidence: float = Field(default=0.35, alias="ALERT_WALL_MIN_CONFIDENCE", ge=0.0, le=1.0)
    alert_sign_min_confidence: float = Field(default=0.5, alias="ALERT_SIGN_MIN_CONFIDENCE", ge=0.0, le=1.0)
    alert_door_info_min_area: float = Field(default=0.08, alias="ALERT_DOOR_INFO_MIN_AREA", ge=0.0, le=1.0)
    alert_door_state_min_margin: float = Field(default=0.03, alias="ALERT_DOOR_STATE_MIN_MARGIN", ge=0.0, le=2.0)
    # A CLIP margin this large decides the door state alone when the pixel vote abstains.
    alert_door_state_strong_margin: float = Field(
        default=0.08, alias="ALERT_DOOR_STATE_STRONG_MARGIN", ge=0.0, le=2.0
    )
    alert_door_calibration_dir: str = Field(default="", alias="ALERT_DOOR_CALIBRATION_DIR")
    # Door warning gate is area-only. The legacy height field is accepted but ignored.
    alert_door_min_area: float = Field(default=0.35, alias="ALERT_DOOR_MIN_AREA", ge=0.0, le=1.0)
    alert_door_min_height: float = Field(default=0.7, alias="ALERT_DOOR_MIN_HEIGHT", ge=0.0, le=1.0)
    alert_sign_keywords: str = Field(
        default="EXIT,STOP,DANGER,CAUTION,WARNING,PUSH,PULL,NO ENTRY,TOILET,WC,ELEVATOR,STAIRS,خروج,توقف,خطر,تحذير,احذر,ادفع,اسحب,ممنوع الدخول,مرحاض,دورة مياه,مصعد,درج,سلالم",
        alias="ALERT_SIGN_KEYWORDS",
    )
    alert_obstacle_classes: str = Field(
        default="person,chair,bench,bicycle,motorcycle,car,dog,cat,suitcase,potted plant,dining table,desk,couch,bed,stairs,staircase,trash can,pole,pillar,table,bus,truck,stroller,wheelchair,cabinet,box",
        alias="ALERT_OBSTACLE_CLASSES",
    )
    # Warning policy: only these may be a red warning (banner + sound + vibration).
    # Allowed values: wall, door (state unknown), closed door, camera_blocked. Every
    # other event (chair, couch, bed, TV, person, open door, signs...) is information.
    alert_warning_classes: str = Field(
        default="wall,door,closed door,camera_blocked",
        alias="ALERT_WARNING_CLASSES",
    )
    # Camera blocked ("Something very close to the camera"): flat, unsharp frames with
    # nothing recognised, sustained for this long. Phone logs: normal scenes have
    # vision_sharpness median 0.01-0.35, dark/blocked 0.0004-0.0015.
    alert_camera_blocked_max_sharpness: float = Field(
        default=0.004, alias="ALERT_CAMERA_BLOCKED_MAX_SHARPNESS", ge=0.0, le=1.0
    )
    alert_camera_blocked_seconds: float = Field(
        default=0.8, alias="ALERT_CAMERA_BLOCKED_SECONDS", ge=0.0, le=10.0
    )
    # Max cosine distance vs recent session embeddings to treat a frame as near-duplicate (Task 41).
    frame_embedding_duplicate_max_distance: float = Field(
        default=0.06,
        alias="FRAME_EMBEDDING_DUPLICATE_MAX_DISTANCE",
        ge=0.0,
        le=0.5,
    )
    # How many prior session embeddings to compare during ingest (Task 41; uses VisualMemory.search_similar).
    frame_embedding_dedup_lookback: int = Field(
        default=8,
        alias="FRAME_EMBEDDING_DEDUP_LOOKBACK",
        ge=1,
        le=100,
    )
    # Task 65: when true, VLM errors become 503 instead of grounded high-uncertainty 200.
    questions_vlm_fail_closed: bool = Field(default=False, alias="QUESTIONS_VLM_FAIL_CLOSED")
    # Derived-evidence (labels/OCR text, never pixels) retention in visual memory.
    visual_memory_retention_seconds: int = Field(
        default=3600, alias="VISUAL_MEMORY_RETENTION_SECONDS", ge=60, le=86_400
    )

    # ----- Vision providers (local files only; nothing is downloaded) -----
    vision_detector: Literal["none", "yolo_onnx", "ultralytics"] = Field(default="none", alias="VISION_DETECTOR")
    vision_detector_model_path: str = Field(default="", alias="VISION_DETECTOR_MODEL_PATH")
    vision_detector_labels_path: str = Field(default="", alias="VISION_DETECTOR_LABELS_PATH")
    vision_device: Literal["cpu", "cuda"] = Field(default="cpu", alias="VISION_DEVICE")
    vision_rotation_retry_enabled: bool = Field(default=False, alias="VISION_ROTATION_RETRY_ENABLED")
    vision_mild_blur_tolerance_enabled: bool = Field(default=False, alias="VISION_MILD_BLUR_TOLERANCE_ENABLED")
    vision_rotation_retry_interval_ms: int = Field(
        default=5000, alias="VISION_ROTATION_RETRY_INTERVAL_MS", ge=1000, le=60_000,
    )
    vision_detection_min_confidence: float = Field(
        default=0.5,
        alias="VISION_DETECTOR_MIN_CONFIDENCE",
        validation_alias=AliasChoices("VISION_DETECTOR_MIN_CONFIDENCE", "VISION_DETECTION_MIN_CONFIDENCE"),
        ge=0.0,
        le=1.0,
    )
    # Optional per-class overrides, e.g. "door:0.2,closed door:0.2" (open-vocabulary models).
    vision_detection_class_min_confidence: str = Field(
        default="", alias="VISION_DETECTOR_CLASS_MIN_CONFIDENCE"
    )
    vision_blur_min_sharpness: float = Field(default=0.08, alias="VISION_BLUR_MIN_SHARPNESS", ge=0.0, le=1.0)
    vision_detection_iou: float = Field(default=0.45, alias="VISION_DETECTION_IOU", ge=0.0, le=1.0)
    vision_ocr: Literal["none", "paddleocr"] = Field(default="none", alias="VISION_OCR")
    vision_ocr_language: Literal["en", "ar"] = Field(default="en", alias="VISION_OCR_LANGUAGE")
    vision_ocr_det_model_dir: str = Field(default="", alias="VISION_OCR_DET_MODEL_DIR")
    vision_ocr_rec_model_dir: str = Field(default="", alias="VISION_OCR_REC_MODEL_DIR")
    # Optional recognition model for the other language (ar when VISION_OCR_LANGUAGE=en, and
    # vice versa). When set, every OCR pass reads both languages and merges the lines.
    vision_ocr_secondary_rec_model_dir: str = Field(default="", alias="VISION_OCR_SECONDARY_REC_MODEL_DIR")
    # PaddleOCR 3.x text-line orientation (optional but recommended when use_textline_orientation is on).
    vision_ocr_textline_orientation_model_dir: str = Field(
        default="", alias="VISION_OCR_TEXTLINE_ORIENTATION_MODEL_DIR"
    )
    # PaddleOCR 3.x only: MKL-DNN (oneDNN) on CPU. Default false avoids PaddlePaddle 3.3.x PIR crashes.
    vision_ocr_enable_mkldnn: bool = Field(default=False, alias="VISION_OCR_ENABLE_MKLDNN")
    vision_ocr_min_confidence: float = Field(default=0.5, alias="VISION_OCR_MIN_CONFIDENCE", ge=0.0, le=1.0)
    vision_step_timeout_seconds: float = Field(default=10.0, alias="VISION_STEP_TIMEOUT_SECONDS", ge=0.5, le=120.0)
    # Background OCR on a frame with a sign takes ~5-8 s on the demo laptop (CPU,
    # EN+AR). A shorter limit discarded every result. Boxes and warnings use the
    # separate live detection lane, so this never delays them.
    vision_ocr_frame_timeout_seconds: float = Field(
        default=12.0, alias="VISION_OCR_FRAME_TIMEOUT_SECONDS", ge=0.1, le=30.0,
    )
    # Opt-in: run OCR in a separate child process. Off by default: in-process OCR
    # (as before) is the known-good path for Read text.
    vision_ocr_process_enabled: bool = Field(default=False, alias="VISION_OCR_PROCESS_ENABLED")
    # Longest side of the image the OCR text DETECTOR sees (0 = no cap). The
    # 720x960 stream made detection ~2.8 s; 640 matches the old 480x640 frames
    # (~1.5 s) while recognition still reads sharp full-resolution crops.
    vision_ocr_det_max_side: int = Field(default=640, alias="VISION_OCR_DET_MAX_SIDE", ge=0, le=4096)
    vision_ocr_first_call_timeout_seconds: float = Field(
        default=30.0,
        alias="VISION_OCR_FIRST_CALL_TIMEOUT_SECONDS",
        ge=0.5,
        le=180.0,
    )
    vision_max_side: int = Field(default=1280, alias="VISION_MAX_SIDE", ge=64, le=4096)
    vision_threads: int = Field(default=2, alias="VISION_THREADS", ge=1, le=16)
    vision_reload_cooldown_seconds: float = Field(
        default=60.0, alias="VISION_RELOAD_COOLDOWN_SECONDS", ge=1.0, le=3600.0
    )
    embedding_provider: Literal["none", "openclip"] = Field(default="none", alias="EMBEDDING_PROVIDER")
    embedding_model_path: str = Field(default="", alias="EMBEDDING_MODEL_PATH")
    embedding_device: Literal["cpu", "cuda"] = Field(default="cpu", alias="EMBEDDING_DEVICE")
    embedding_dimensions: int = Field(default=512, alias="EMBEDDING_DIMENSIONS", ge=64, le=4096)
    openclip_model_arch: str = Field(default="ViT-B-32", alias="OPENCLIP_MODEL_ARCH")
    database_url: str = Field(default="", alias="DATABASE_URL")
    visual_memory_backend: Literal["memory", "postgres"] = Field(
        default="memory", alias="VISUAL_MEMORY_BACKEND"
    )

    @model_validator(mode="after")
    def _stored_bound_covers_active_cap(self) -> "Settings":
        if self.max_stored_sessions < self.max_active_sessions:
            raise ValueError("MAX_STORED_SESSIONS must be >= MAX_ACTIVE_SESSIONS")
        return self

    @property
    def is_local_environment(self) -> bool:
        return self.app_env.strip().lower() in _LOCAL_ENVIRONMENTS

    @property
    def legacy_auth_allowed(self) -> bool:
        return (
            self.is_local_environment
            and self.session_auth_legacy_ack.strip() == LEGACY_AUTH_ACK_VALUE
            and not self.media_streaming_enabled
        )

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        if "*" in origins and not self.is_local_environment:
            raise ValueError("CORS_ORIGINS='*' is only allowed when APP_ENV is development/test.")
        return origins


@lru_cache
def get_settings() -> Settings:
    return Settings()
