"""Controlled frame ingestion: owner frame -> vision pipeline -> evidence stores.

Order of checks (cheapest and most privacy-relevant first; nothing touches the
image bytes until all of them pass):
  1. session active and camera consent granted (403 / 409);
  2. per-session rate limit and minimum sampling interval (429 + Retry-After);
  3. one frame in flight per session (429) and a global concurrency bound
     (503 + Retry-After): backpressure instead of an unbounded queue;
  4. duplicate suppression: an identical frame (SHA-256 of the bytes) recently
     seen in this session is answered from the earlier result, not re-run;
  5. the pipeline validates format/size/dimensions/timestamp, decodes, runs the
     configured providers with timeouts, and is CANCELLED between stages if
     consent is withdrawn or the session ends meanwhile;
  6. consent is re-checked AFTER processing; evidence is only stored if it is
     still granted (a withdrawal during inference discards the result).

Never stored or logged: image bytes, pixels, hashes, OCR text, tokens.
Logged: reason codes, counts, latencies.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.core.datetime_utils import utc_now
from app.core.exceptions import (
    ConflictError,
    ForbiddenError,
    ServiceUnavailableError,
    TooManyRequestsError,
)
from app.schemas.evidence import FrameEvidence, OcrLine
from app.services.memory.visual_memory import VisualMemory, VisualMemoryRefused
from app.services.sessions.rate_limit import SlidingWindowRateLimiter
from app.services.sessions.registry import SessionRegistry
from app.services.storage.memory_store import SessionStore
from app.services.vision.embeddings.similarity import cosine_distance
from app.services.vision.color_brightness import SceneAppearance, analyze_central_region
from app.services.vision.image_validation import ImageValidationError
from app.services.vision.pipeline import ConsentRequired, ProcessingCancelled, VisionResult
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.providers import reading_order
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from app.services.vision.factory import VisionRuntime
from app.services.vision.frame_persistence import persist_frame_metadata
from app.services.vision.session_frame import process_session_frame

logger = logging.getLogger(__name__)

_DEDUP_WINDOW = 8


@dataclass(frozen=True)
class IngestOutcome:
    status: str  # complete | partial | unavailable | duplicate
    frame_id: UUID | None
    evidence: FrameEvidence | None
    issues: tuple[str, ...]
    quality_issues: tuple[str, ...]
    timings_ms: dict[str, float]
    stored: bool


@dataclass(frozen=True)
class ReadTextOutcome:
    frame_id: UUID | None
    captured_at: datetime | None
    lines: tuple[OcrLine, ...]
    refreshed: bool = False


@dataclass(frozen=True)
class SemanticFrameHit:
    evidence: FrameEvidence
    similarity: float


@dataclass
class _SessionState:
    last_accepted: float | None = None
    in_flight: bool = False
    recent: OrderedDict[str, IngestOutcome] = field(default_factory=OrderedDict)


class FrameIngestionService:
    def __init__(
        self,
        *,
        registry: SessionRegistry,
        store: SessionStore,
        visual_memory: VisualMemory,
        runtime: VisionRuntime,
        min_interval_ms: int,
        rate_limit_per_minute: int,
        max_concurrent: int,
        retention: timedelta,
        clock: Callable[[], datetime] = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
        max_tracked_sessions: int = 10_000,
        embedding_duplicate_max_distance: float = 0.06,
        embedding_dedup_lookback: int = 8,
        vlm_frame_cache: EphemeralVlmFrameCache | None = None,
        alerts: object | None = None,
    ) -> None:
        self._registry = registry
        self._store = store
        self._memory = visual_memory
        self._runtime = runtime
        self._vlm_frame_cache = vlm_frame_cache
        # Bonus B-01 (PROPOSED): ProactiveAlertService, only when PROACTIVE_ALERTS_ENABLED=true.
        self._alerts = alerts
        self._min_interval = min_interval_ms / 1000.0
        self._limiter = SlidingWindowRateLimiter(
            max_requests=rate_limit_per_minute, window_seconds=60, clock=clock, max_tracked_keys=max_tracked_sessions
        )
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self._retention = retention
        self._clock = clock
        self._monotonic = monotonic
        self._lock = threading.Lock()
        self._sessions: OrderedDict[UUID, _SessionState] = OrderedDict()
        self._max_sessions = max_tracked_sessions
        self._embedding_dup_max_distance = embedding_duplicate_max_distance
        self._embedding_dedup_lookback = max(1, min(embedding_dedup_lookback, 100))
        self.counters: dict[str, int] = {}

    # ----- public ---------------------------------------------------------------------

    def ingest(
        self,
        *,
        session_id: UUID,
        image_bytes: bytes,
        content_type: str | None,
        captured_at: datetime,
        run_ocr: bool = True,
    ) -> IngestOutcome:
        self._require_camera_consent(session_id)

        decision = self._limiter.check(str(session_id))
        if not decision.allowed:
            self._count("rejected_rate_limit")
            raise TooManyRequestsError(
                "Frame rate limit exceeded for this session.",
                retry_after_seconds=decision.retry_after_seconds,
                error="frame_rate_limited",
            )

        digest = hashlib.sha256(image_bytes).hexdigest()
        with self._lock:
            state = self._state(session_id)
            if digest in state.recent:
                self._count("duplicate")
                previous = state.recent[digest]
                return IngestOutcome("duplicate", previous.frame_id, None, previous.issues,
                                     previous.quality_issues, {}, False)
            now = self._monotonic()
            if state.last_accepted is not None and now - state.last_accepted < self._min_interval:
                wait = self._min_interval - (now - state.last_accepted)
                self._count("rejected_sampling_interval")
                raise TooManyRequestsError(
                    "Frames are being sent faster than the sampling interval.",
                    retry_after_seconds=max(1, round(wait + 0.499)),
                    error="frame_sampling_interval",
                )
            if state.in_flight:
                self._count("rejected_in_flight")
                raise TooManyRequestsError(
                    "A frame for this session is still being processed.",
                    retry_after_seconds=1,
                    error="frame_in_flight",
                )
            if not self._slots.acquire(blocking=False):
                self._count("rejected_backpressure")
                raise ServiceUnavailableError(
                    "Frame processing is at capacity. Retry shortly.",
                    error="frame_backpressure",
                    retry_after_seconds=1,
                )
            state.in_flight = True
            previous_accepted, state.last_accepted = state.last_accepted, now

        try:
            result = self._process(session_id, image_bytes, content_type, captured_at, run_ocr)
            near = self._near_duplicate_match(session_id, result)
            if near is not None:
                self._refresh_near_duplicate(session_id, near, result)
                if result.evidence is not None and self._alerts is not None:
                    try:
                        # Use fresh detection geometry, but cite the retained
                        # observation rather than an unstored duplicate's id.
                        self._alerts.observe_door(result.evidence.model_copy(update={"frame_id": near.frame_id}))
                    except Exception as exc:  # noqa: BLE001 - alerts are best-effort
                        logger.warning("frame ingest: near-duplicate door evaluation failed (%s)", type(exc).__name__)
                self._count("near_duplicate")
                with self._lock:
                    self._state(session_id).last_accepted = previous_accepted
                return IngestOutcome(
                    "duplicate",
                    near.frame_id,
                    None,
                    (*result.issues, "near_duplicate"),
                    result.quality_issues,
                    result.timings_ms,
                    False,
                )
            stored = self._store_if_still_consented(session_id, result)
            if (
                stored
                and result.evidence is not None
                and result.preview_rgb is not None
                and self._vlm_frame_cache is not None
            ):
                rgb, width, height = result.preview_rgb
                self._vlm_frame_cache.put(session_id, result.evidence.frame_id, rgb, width, height)
            if stored and result.evidence is not None and self._alerts is not None:
                try:
                    self._alerts.observe(result.evidence, preview_rgb=result.preview_rgb)
                except Exception as exc:  # noqa: BLE001 - alerts are best-effort, never block ingest
                    logger.warning("frame ingest: alert evaluation failed (%s)", type(exc).__name__)
        except ImageValidationError:
            # A rejected (invalid/stale) frame does not use up the sampling slot,
            # so the client's next valid frame is not delayed. It still counted
            # against the per-minute rate limit above.
            self._count("rejected_validation")
            with self._lock:
                self._state(session_id).last_accepted = previous_accepted
            raise
        finally:
            self._slots.release()
            with self._lock:
                self._state(session_id).in_flight = False

        outcome = IngestOutcome(
            status=result.status,
            frame_id=result.evidence.frame_id if result.evidence else None,
            evidence=result.evidence if stored else None,
            issues=result.issues,
            quality_issues=result.quality_issues,
            timings_ms=result.timings_ms,
            stored=stored,
        )
        with self._lock:
            recent = self._state(session_id).recent
            recent[digest] = outcome
            while len(recent) > _DEDUP_WINDOW:
                recent.popitem(last=False)
        self._count(f"processed_{result.status}")
        stats = getattr(self._runtime, "latency", None)
        if stats is not None:
            stats.add(result.timings_ms)
        logger.info(
            "frame ingest: status=%s issues=%s stored=%s decode_ms=%s detection_ms=%s ocr_ms=%s",
            result.status, ",".join(result.issues) or "-", stored,
            result.timings_ms.get("decode"), result.timings_ms.get("detection"), result.timings_ms.get("ocr"),
        )
        return outcome

    def forget_session(self, session_id: UUID) -> int:
        """Delete derived evidence and ingestion state of an ended/expired session."""
        with self._lock:
            self._sessions.pop(session_id, None)
        if self._vlm_frame_cache is not None:
            self._vlm_frame_cache.forget_session(session_id)
        if self._alerts is not None:
            self._alerts.forget_session(session_id)
        removed = self._store.delete_frames(session_id)
        removed_memory = self._memory.delete_session(session_id)
        return removed + removed_memory

    def read_latest_text(self, session_id: UUID, *, max_age_seconds: float = 3.0) -> ReadTextOutcome:
        """Return readable OCR lines, refreshing stale OCR from the ephemeral newest frame."""
        self._require_camera_consent(session_id)
        recent = self._store.list_recent_frame_evidence(session_id, limit=1)
        if not recent:
            return ReadTextOutcome(None, None, ())
        evidence = recent[0]
        ocr_run = evidence.provenance.ocr if evidence.provenance is not None else None
        stale = (
            ocr_run is None
            or ocr_run.status != "ok"
            or (self._clock() - evidence.captured_at).total_seconds() > max_age_seconds
        )
        refreshed = False
        if stale and self._vlm_frame_cache is not None:
            cached = self._vlm_frame_cache.get(session_id, evidence.frame_id)
            if cached is not None:
                lines, run = self._runtime.pipeline().read_text(
                    DecodedImage(cached.width, cached.height, cached.rgb)
                )
                if run.status == "ok" and evidence.provenance is not None:
                    provenance = evidence.provenance.model_copy(update={"ocr": run})
                    evidence = evidence.model_copy(update={"ocr_lines": lines, "provenance": provenance})
                    self._store.refresh_frame(evidence)
                    self._memory.refresh(evidence, retention=self._retention, now=self._clock())
                    refreshed = True
        lines = tuple(
            reading_order([line for line in evidence.ocr_lines if len(line.text.strip()) >= 2 and line.confidence >= 0.6])
        )
        return ReadTextOutcome(evidence.frame_id, evidence.captured_at, lines, refreshed)

    def analyze_latest_appearance(self, session_id: UUID) -> tuple[UUID, datetime, SceneAppearance] | None:
        """Analyze colour and luminance from the newest ephemeral frame preview."""
        self._require_camera_consent(session_id)
        recent = self._store.list_recent_frame_evidence(session_id, limit=1)
        if not recent or self._vlm_frame_cache is None:
            return None
        evidence = recent[0]
        cached = self._vlm_frame_cache.get(session_id, evidence.frame_id)
        if cached is None:
            return None
        return (
            evidence.frame_id,
            evidence.captured_at,
            analyze_central_region(cached.rgb, cached.width, cached.height),
        )

    def search_by_meaning(self, session_id: UUID, text: str, *, limit: int = 12) -> list[SemanticFrameHit]:
        """Encode text with CLIP and search derived frame evidence in one session."""
        query = text.strip()
        if not query or len(query) > 200:
            raise ValueError("search text must contain 1 to 200 characters")
        embed_text = getattr(self._runtime.pipeline().embedder, "embed_text", None)
        if not callable(embed_text):
            raise RuntimeError("text-to-image search is unavailable")
        vector = embed_text(query)
        hits = self._memory.search_similar(session_id, vector, limit=max(1, min(limit, 20)))
        evidence_by_id = {
            item.frame_id: item
            for item in self._memory.fetch_observations(session_id, [hit.frame_id for hit in hits])
            if item.session_id == session_id
        }
        return [
            SemanticFrameHit(
                evidence=evidence_by_id[hit.frame_id],
                similarity=max(0.0, min(1.0, 1.0 - hit.distance / 2.0)),
            )
            for hit in hits
            if hit.frame_id in evidence_by_id
        ]

    def sweep(self) -> int:
        """Forget sessions that are no longer active; purge expired visual memory.

        Called after each session-cleanup run, so expiry (which has no request)
        also deletes derived evidence.
        """
        with self._lock:
            tracked = list(self._sessions)
        removed = 0
        for session_id in tracked:
            if not self._is_active(session_id):
                removed += self.forget_session(session_id)
        removed += self._memory.purge_expired(self._clock())
        return removed

    # ----- internals -------------------------------------------------------------------

    def _count(self, key: str) -> None:
        self.counters[key] = self.counters.get(key, 0) + 1

    def _near_duplicate_match(self, session_id: UUID, result: VisionResult) -> FrameEvidence | None:
        """CLIP near-duplicate within the session (after pipeline, before store).

        Uses ``VisualMemory.search_similar`` for session-scoped historical frames,
        then falls back to the session store recent list. No match without embeddings.
        """
        ev = result.evidence
        if ev is None or ev.clip_embedding is None:
            return None
        query = ev.clip_embedding
        limit = self._embedding_dedup_lookback
        try:
            hits = self._memory.search_similar(session_id, query, limit=limit)
        except Exception:
            hits = []
        for h in hits:
            if h.frame_id == ev.frame_id:
                continue
            if h.distance > self._embedding_dup_max_distance:
                break
            prior = self._resolve_stored_frame(session_id, h.frame_id)
            if prior is not None:
                return prior
        for previous in self._store.list_recent_frame_evidence(session_id, limit=limit):
            if previous.session_id != session_id or previous.clip_embedding is None:
                continue
            if previous.frame_id == ev.frame_id:
                continue
            try:
                if cosine_distance(query, previous.clip_embedding) <= self._embedding_dup_max_distance:
                    return previous
            except ValueError:
                continue
        return None

    def _resolve_stored_frame(self, session_id: UUID, frame_id: UUID) -> FrameEvidence | None:
        for frame in self._store.list_recent_frame_evidence(session_id, limit=100):
            if frame.frame_id == frame_id:
                return frame
        try:
            batch = self._memory.fetch_observations(session_id, [frame_id])
        except Exception:
            return None
        return batch[0] if batch else None

    def _refresh_near_duplicate(
        self,
        session_id: UUID,
        previous: FrameEvidence,
        result: VisionResult,
    ) -> None:
        """Keep unchanged live scenes current without storing duplicate evidence."""
        current = result.evidence
        if current is None or current.captured_at <= previous.captured_at:
            return
        if not self._still_consented(session_id):
            self._count("discarded_after_withdrawal")
            raise ForbiddenError(
                "Camera consent was withdrawn during processing; the result was discarded.",
                error="consent_withdrawn",
            )
        refreshed = previous.model_copy(update={"captured_at": current.captured_at})
        if getattr(self._alerts, "proximity_only", False) and current.provenance is not None:
            # Semantic similarity is not identical geometry. The active warning
            # overlay needs fresh boxes even when the memory entry is reused.
            provenance = previous.provenance.model_copy(update={
                "detection": current.provenance.detection,
                "processed_width": current.provenance.processed_width,
                "processed_height": current.provenance.processed_height,
                "quality_issues": current.provenance.quality_issues,
            }) if previous.provenance is not None else current.provenance
            refreshed = refreshed.model_copy(update={
                "detections": current.detections, "provenance": provenance,
                "quality_score": current.quality_score,
            })
        store_updated = self._store.refresh_frame(refreshed)
        memory_updated = self._memory.refresh(
            refreshed,
            retention=self._retention,
            now=self._clock(),
        )
        if not store_updated or not memory_updated:
            logger.warning("near-duplicate freshness refresh missed stored evidence")

    def _state(self, session_id: UUID) -> _SessionState:
        state = self._sessions.get(session_id)
        if state is None:
            state = _SessionState()
            self._sessions[session_id] = state
            while len(self._sessions) > self._max_sessions:
                self._sessions.popitem(last=False)
        else:
            self._sessions.move_to_end(session_id)
        return state

    def _is_active(self, session_id: UUID) -> bool:
        try:
            return self._registry.get_session(session_id).status == "active"
        except Exception:  # noqa: BLE001 - unknown/purged session counts as inactive
            return False

    def _require_camera_consent(self, session_id: UUID) -> None:
        session = self._registry.get_session(session_id)
        if session.status != "active":
            raise ConflictError("Session is not active.", error="session_not_active")
        if not session.consent.camera:
            raise ForbiddenError("Camera consent is required to analyse frames.", error="consent_required")

    def _still_consented(self, session_id: UUID) -> bool:
        try:
            session = self._registry.get_session(session_id)
        except Exception:  # noqa: BLE001
            return False
        return session.status == "active" and session.consent.camera

    def _process(self, session_id, image_bytes, content_type, captured_at, run_ocr) -> VisionResult:
        session = self._registry.get_session(session_id)
        try:
            return process_session_frame(
                self._runtime.pipeline(),
                session_id=session_id,
                consent=session.consent,
                session_active=session.status == "active",
                captured_at=captured_at,
                image_bytes=image_bytes,
                declared_mime=content_type,
                should_continue=lambda: self._still_consented(session_id),
                run_ocr=run_ocr,
            )
        except (ConsentRequired, ProcessingCancelled) as exc:
            self._count("cancelled_consent")
            raise ForbiddenError(
                "Camera consent was withdrawn or the session ended; the frame was discarded.",
                error="consent_withdrawn",
            ) from exc

    def _store_if_still_consented(self, session_id: UUID, result: VisionResult) -> bool:
        if result.evidence is None:
            return False
        session = self._registry.get_session(session_id)
        if session.status != "active" or not session.consent.camera:
            self._count("discarded_after_withdrawal")
            raise ForbiddenError(
                "Camera consent was withdrawn during processing; the result was discarded.",
                error="consent_withdrawn",
            )
        try:
            persist_frame_metadata(
                store=self._store,
                memory=self._memory,
                evidence=result.evidence,
                expected_session_id=session_id,
                consent=session.consent,
                session_active=True,
                retention=self._retention,
                now=self._clock(),
            )
        except VisualMemoryRefused:
            self._count("memory_refused")
            return False
        return True

    def runtime_status(self):
        return self._runtime.status()

    def metrics(self) -> dict:
        """Content-free counters and latency aggregates (no IDs, text or bytes)."""
        stats = getattr(self._runtime, "latency", None)
        return {
            "counters": dict(self.counters),
            "latency": stats.snapshot() if stats is not None else {},
            "tracked_sessions": len(self._sessions),
        }
