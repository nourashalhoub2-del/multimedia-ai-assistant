"""Bonus B-01 proactive change alerts: evidence deltas → bounded, deduplicated events.

Per session the service compares each newly stored frame with the previous one:

* OCR delta  — text lines not present in the previous frame → ``new_text``;
* label delta — detector labels not present in the previous frame → ``new_object``;
* frame change — layout/histogram change above a threshold, only when no text or
  object alert fired for that frame → ``scene_change``.

Policy: the first frame is a silent baseline; evidence below
``possible_min_confidence`` is ignored; between that and ``min_confidence`` the
message starts with "Possibly"; each dedup key (type + normalised value) is
silenced for ``cooldown_seconds``; alerts can be switched off per session.

Wording rule: messages only describe what the evidence shows ("New text
visible: EXIT"). They never judge safety, never say a path is clear and never
give directions.
"""

from __future__ import annotations

import json
import logging
import threading
import unicodedata
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from app.core.datetime_utils import utc_now
from app.schemas.alerts import AlertEvent, AlertType
from app.schemas.evidence import FrameEvidence
from app.services.alerts.change import FrameSignature, change_score, frame_signature
from app.services.alerts.door import DoorPromptScorer

logger = logging.getLogger(__name__)

TEMPLATES: dict[tuple[AlertType, bool], str] = {
    ("proximity", True): "Large {value} in camera view. Distance unknown.",
    ("proximity", False): "Possible large {value} in camera view. Distance unknown.",
    ("closed_door", True): "Closed door detected ahead.",
    ("closed_door", False): "Possible closed door detected ahead.",
    ("wall", True): "Wall close ahead.",
    ("wall", False): "Wall close ahead.",
    ("sign", True): "Sign: {value}",
    ("sign", False): "Sign: {value}",
    ("new_text", True): "New text visible: {value}",
    ("new_text", False): "Possibly new text visible: {value}",
    ("new_object", True): "New object in view: {value}",
    ("new_object", False): "Possibly a new object in view: {value}",
    ("scene_change", True): "The camera view changed.",
    ("scene_change", False): "The camera view possibly changed.",
}

SPOKEN_TEMPLATES: dict[tuple[AlertType, bool], str] = {
    ("proximity", True): "Large {value} in view. Distance unknown.",
    ("proximity", False): "Possible large {value} in view. Distance unknown.",
    ("closed_door", True): "Closed door ahead.",
    ("closed_door", False): "Maybe a closed door ahead.",
    ("wall", True): "Wall close ahead.",
    ("wall", False): "Wall close ahead.",
    ("sign", True): "Text: {value}",
    ("sign", False): "Maybe text: {value}",
    ("new_object", True): "{value}.",
    ("new_object", False): "Maybe a {value}.",
}

# Preserve the existing event type; value/wording distinguish an unspecified door.
DOOR_LABELS = frozenset({"door", "closed door"})

DEFAULT_SIGN_TERMS = (
    "NO ENTRY",
    "WARNING",
    "CAUTION",
    "DANGER",
    "EXIT",
    "STOP",
    "PUSH",
    "PULL",
    "TOILET",
    "WC",
    "ELEVATOR",
    "STAIRS",
    "ممنوع الدخول",
    "تحذير",
    "احذر",
    "خطر",
    "مخرج",
    "توقف",
    "ادفع",
    "اسحب",
    "خروج",
    "مرحاض",
    "دورة مياه",
    "مصعد",
    "درج",
    "سلالم",
)

DEFAULT_OBSTACLE_LABELS = (
    "person",
    "chair",
    "bench",
    "bicycle",
    "car",
    "dog",
    "suitcase",
    "potted plant",
    "dining table",
    "couch",
    "bed",
    "tv",
)


@dataclass(frozen=True)
class AlertPolicy:
    proximity_only: bool = False
    min_confidence: float = 0.6
    possible_min_confidence: float = 0.35
    cooldown_seconds: float = 20.0
    scene_change_threshold: float = 0.35
    max_events_per_session: int = 200
    max_sessions: int = 10_000
    closed_door_min_probability: float = 0.32
    closed_door_min_margin: float = -0.02
    sign_terms: tuple[str, ...] = DEFAULT_SIGN_TERMS
    obstacle_labels: tuple[str, ...] = DEFAULT_OBSTACLE_LABELS
    # Internal legacy name; applies to both "door" and "closed door" detector boxes.
    detector_closed_door_min_confidence: float = 0.35
    # Only warn about a door that is close: its box must cover at least this
    # fraction of the frame, or this fraction of the frame height (0 = no size check).
    door_min_area: float = 0.0
    door_min_height: float = 0.0
    wall_min_area: float = 0.40

    def __post_init__(self) -> None:
        if not 0.0 <= self.possible_min_confidence <= self.min_confidence <= 1.0:
            raise ValueError("need 0 <= possible_min_confidence <= min_confidence <= 1")
        if self.cooldown_seconds < 20 or not 0.0 < self.scene_change_threshold <= 1.0:
            raise ValueError("invalid cooldown or scene change threshold")
        if self.max_events_per_session < 1 or self.max_sessions < 1:
            raise ValueError("limits must be >= 1")
        if not 0.0 <= self.closed_door_min_probability <= 1.0:
            raise ValueError("closed-door probability must be between 0 and 1")
        if not -2.0 <= self.closed_door_min_margin <= 2.0:
            raise ValueError("closed-door margin must be between -2 and 2")
        if not 0.0 <= self.detector_closed_door_min_confidence <= 1.0:
            raise ValueError("detector closed-door confidence must be between 0 and 1")
        if not (0.0 <= self.door_min_area <= 1.0 and 0.0 <= self.door_min_height <= 1.0):
            raise ValueError("door size thresholds must be between 0 and 1")
        if not 0 <= self.wall_min_area <= 1:
            raise ValueError("wall area threshold must be between 0 and 1")


def _norm(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _spoken_message(alert_type: AlertType, confident: bool, value: str) -> str | None:
    template = SPOKEN_TEMPLATES.get((alert_type, confident))
    if template is None:
        return None
    if alert_type == "new_object" and confident and value:
        value = value[0].upper() + value[1:]
    return template.format(value=value)


@dataclass
class _SessionState:
    enabled: bool = True
    baseline_set: bool = False
    texts: dict[str, str] = field(default_factory=dict)  # norm -> display
    labels: set[str] = field(default_factory=set)
    proximity_labels: set[str] = field(default_factory=set)
    signature: FrameSignature | None = None
    signs: set[str] = field(default_factory=set)
    last_alerted: dict[str, datetime] = field(default_factory=dict)
    events: deque = field(default_factory=deque)
    seq: int = 0
    door_seen_at: datetime | None = None
    door_confidence: float = 0.0
    door_was_close: bool = False


class ProactiveAlertService:
    def __init__(
        self,
        policy: AlertPolicy | None = None,
        *,
        clock: Callable[[], datetime] = utc_now,
        clip_text_encoder: object | None = None,
    ) -> None:
        self._policy = policy or AlertPolicy()
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: dict[UUID, _SessionState] = {}
        self._door_scorer = DoorPromptScorer(clip_text_encoder) if clip_text_encoder is not None else None
        self._sign_terms = tuple((_norm(term), term) for term in self._policy.sign_terms if _norm(term))
        self._obstacle_labels = {_norm(label) for label in self._policy.obstacle_labels if _norm(label)}

    # ----- configuration -------------------------------------------------------------

    @property
    def proximity_only(self) -> bool:
        return self._policy.proximity_only

    def set_enabled(self, session_id: UUID, enabled: bool) -> None:
        with self._lock:
            state = self._state(session_id)
            if state.enabled != enabled:
                state.proximity_labels.clear()
            state.enabled = enabled

    def is_enabled(self, session_id: UUID) -> bool:
        with self._lock:
            state = self._sessions.get(session_id)
            return True if state is None else state.enabled

    # ----- ingestion -----------------------------------------------------------------

    def observe(
        self,
        evidence: FrameEvidence,
        *,
        preview_rgb: tuple[bytes, int, int] | None = None,
        detection_only: bool = False,
    ) -> list[AlertEvent]:
        """Compare a stored frame with the session's previous one; return new alerts."""
        if self._policy.proximity_only:
            return self.observe_proximity(evidence)
        proximity_events = self.observe_proximity(evidence)
        p = self._policy
        texts = self._usable(((line.text, line.confidence) for line in evidence.ocr_lines)) if not detection_only else {}
        labels = self._usable(((d.label, d.confidence) for d in evidence.detections))
        signs = self._signs(evidence) if not detection_only else {}
        signature = None
        if preview_rgb is not None:
            try:
                signature = frame_signature(*preview_rgb)
            except ValueError:
                signature = None
        now = self._clock()

        with self._lock:
            state = self._state(evidence.session_id)
            candidates: list[tuple[AlertType, str, str, float, bool, bool]] = []
            for key, (display, conf) in signs.items():
                candidates.append(("sign", key, display, conf, True, conf >= p.min_confidence))
            detected_door = self._detected_door(evidence, state, now)
            if detected_door is not None:
                label, confidence = detected_door
                candidates.append(
                    ("closed_door", "closed", label, confidence, True, True)
                )
            else:
                door_score = self._score_door(evidence)
                if door_score is not None:
                    candidates.append(("closed_door", "closed", "", door_score, True, False))
            wall_confidence = self._large_wall_confidence(evidence)
            if wall_confidence is not None:
                candidates.append(("wall", "large", "", wall_confidence, True, True))
            if state.baseline_set and not detection_only:
                for key, (display, conf) in texts.items():
                    if key not in state.texts and not any(sign_key in key for sign_key in signs):
                        candidates.append(("new_text", key, display, conf, False, conf >= p.min_confidence))
                for key, (display, conf) in labels.items():
                    if key not in ("wall", "door", "closed door") and key not in state.labels:
                        announce = key in self._obstacle_labels and conf >= p.min_confidence
                        candidates.append(("new_object", key, display, conf, announce, conf >= p.min_confidence))
                if not candidates and signature is not None and state.signature is not None:
                    score = change_score(state.signature, signature)
                    if score >= p.scene_change_threshold:
                        candidates.append(("scene_change", "view", "", min(1.0, score), False, True))

            if not detection_only:
                state.baseline_set = True
                state.texts = {k: v[0] for k, v in texts.items()}
                state.labels = set(labels)
                state.signs = set(signs)
                if signature is not None:
                    state.signature = signature

            emitted = self._emit(state, evidence, candidates, now) if state.enabled else []
            trace = {
                "frame_id": str(evidence.frame_id), "enabled": state.enabled,
                "captured_at": evidence.captured_at.isoformat(),
                "capture_age_seconds": (now-evidence.captured_at).total_seconds(),
                "detection_status": evidence.provenance.detection.status if evidence.provenance else None,
                "detections": [{"label": d.label, "confidence": d.confidence,
                    "area": (d.bbox.x_max-d.bbox.x_min)*(d.bbox.y_max-d.bbox.y_min),
                    "height": d.bbox.y_max-d.bbox.y_min,
                    "door_confidence_pass": d.confidence >= p.detector_closed_door_min_confidence,
                    "door_size_pass": self._door_is_close(d.bbox),
                    "wall_confidence_pass": d.confidence >= p.min_confidence,
                    "wall_size_pass": (d.bbox.x_max-d.bbox.x_min)*(d.bbox.y_max-d.bbox.y_min) >= p.wall_min_area,
                    "warning_label": _norm(d.label) in {"door", "closed door", "wall"} | self._obstacle_labels,
                    } for d in evidence.detections],
                "sign_keywords": list(signs),
                "sign_checks": [{"keyword": term, "confidence": line.confidence,
                    "confidence_pass": line.confidence >= p.min_confidence}
                    for line in evidence.ocr_lines for key, term in self._sign_terms
                    if key in _norm(line.text)],
                "door_memory_age_seconds": (evidence.captured_at-state.door_seen_at).total_seconds()
                    if state.door_seen_at is not None else None,
                "candidates": [{"type": c[0], "confidence": c[3],
                    "decision": "emitted" if any(e.dedup_key == f"{c[0]}:{c[1]}" for e in emitted)
                    else "cooldown" if state.enabled else "disabled"} for c in candidates],
                "emitted": [e.alert_type for e in proximity_events + emitted],
            }
            logger.debug("proactive_alert_frame %s", json.dumps(trace, ensure_ascii=False))
            return proximity_events + emitted

    def observe_door(self, evidence: FrameEvidence) -> list[AlertEvent]:
        """Evaluate fresh warnings while citing the retained near-duplicate frame."""
        if self._policy.proximity_only:
            return self.observe_proximity(evidence)
        return self.observe(evidence)

    def observe_detection(self, evidence: FrameEvidence) -> list[AlertEvent]:
        """Publish door/wall/occupancy warnings before slow OCR or embedding."""
        return self.observe(evidence, detection_only=True)

    def observe_proximity(self, evidence: FrameEvidence) -> list[AlertEvent]:
        """A large, confident box is a visual cue, never a measured distance.

        Fresh normal views rearm the edge trigger. A continuous large detection
        stays silent even after cooldown, including semantically duplicate frames.
        Constants are mirrored by Flutter's largeInView helper for red overlays.
        """
        now = self._clock()
        age = (now - evidence.captured_at).total_seconds()
        provenance = evidence.provenance
        if age < 0 or age > 5 or provenance is None or provenance.detection.status != "ok":
            return []
        large: dict[str, float] = {}
        for detection in evidence.detections:
            label = _norm(detection.label)
            box = detection.bbox
            area = (box.x_max-box.x_min) * (box.y_max-box.y_min)
            if label in self._obstacle_labels and detection.confidence >= self._policy.min_confidence and area >= 0.40:
                large[label] = max(large.get(label, 0.0), detection.confidence)
        with self._lock:
            state = self._state(evidence.session_id)
            new = set(large) - state.proximity_labels
            state.proximity_labels = set(large)
            if not state.enabled:
                return []
            candidates = [("proximity", label, label, large[label], True, True) for label in sorted(new)]
            return self._emit(state, evidence, candidates, now)

    # ----- polling / lifecycle ----------------------------------------------------------

    def list_alerts(self, session_id: UUID, *, after_seq: int = 0, limit: int = 50) -> tuple[list[AlertEvent], int]:
        """Events with seq > after_seq (oldest first) and the cursor for the next poll."""
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None:
                return [], after_seq
            events = [e for e in state.events if e.seq > after_seq][: max(1, min(limit, 100))]
            return events, (events[-1].seq if events else max(after_seq, 0))

    def forget_session(self, session_id: UUID) -> int:
        """Drop all alert state and events of a session. Returns events removed."""
        with self._lock:
            state = self._sessions.pop(session_id, None)
            return len(state.events) if state else 0

    # ----- helpers ----------------------------------------------------------------------

    def _usable(self, items) -> dict[str, tuple[str, float]]:
        out: dict[str, tuple[str, float]] = {}
        for value, conf in items:
            key = _norm(value)
            if not key or conf < self._policy.possible_min_confidence:
                continue
            if key not in out or conf > out[key][1]:
                out[key] = (" ".join(value.split()), float(conf))
        return out

    def _signs(self, evidence: FrameEvidence) -> dict[str, tuple[str, float]]:
        found: dict[str, tuple[str, float]] = {}
        for line in evidence.ocr_lines:
            normalised = _norm(line.text)
            if len(normalised) < 3 or line.confidence < self._policy.min_confidence:
                continue
            for key, term in self._sign_terms:
                if key in normalised:
                    previous = found.get(key)
                    if previous is None or line.confidence > previous[1]:
                        found[key] = (term, float(line.confidence))
        return found

    def _score_door(self, evidence: FrameEvidence) -> float | None:
        # A threshold of 1.0 is the explicit off switch used by deployments that
        # rely on detector boxes only.  Do not allow an exact/rounded 1.0 CLIP
        # score to leak through either the normal or near-duplicate path.
        if self._policy.closed_door_min_probability >= 1.0:
            return None
        if self._door_scorer is None or evidence.clip_embedding is None:
            return None
        score = self._door_scorer.score(evidence.clip_embedding)
        if (
            score.probability < self._policy.closed_door_min_probability
            or score.margin < self._policy.closed_door_min_margin
        ):
            return None
        return score.probability

    def _large_wall_confidence(self, evidence: FrameEvidence) -> float | None:
        candidates = [
            detection.confidence
            for detection in evidence.detections
            if _norm(detection.label) == "wall"
            and (detection.bbox.x_max - detection.bbox.x_min)
            * (detection.bbox.y_max - detection.bbox.y_min)
            >= self._policy.wall_min_area
            and detection.confidence >= self._policy.min_confidence
        ]
        return max(candidates, default=None)

    def _door_is_close(self, bbox) -> bool:
        p = self._policy
        if p.door_min_area <= 0 and p.door_min_height <= 0:
            return True
        width = bbox.x_max - bbox.x_min
        height = bbox.y_max - bbox.y_min
        if p.door_min_area > 0 and width * height >= p.door_min_area:
            return True
        return p.door_min_height > 0 and height >= p.door_min_height

    def _detected_door(self, evidence: FrameEvidence, state: _SessionState, now: datetime) -> tuple[str, float] | None:
        """Bridge a brief detector label loss, never extend the last sighting's TTL."""
        if evidence.provenance is None or evidence.provenance.detection.status != "ok":
            return None
        doors = [d for d in evidence.detections if _norm(d.label) in DOOR_LABELS
                 and d.confidence >= self._policy.detector_closed_door_min_confidence]
        if doors:
            close = [d for d in doors if self._door_is_close(d.bbox)]
            best = max(close or doors, key=lambda d: d.confidence)
            if (0 <= (now - evidence.captured_at).total_seconds() <= 5
                    and (state.door_seen_at is None or evidence.captured_at >= state.door_seen_at)):
                state.door_seen_at = evidence.captured_at
                state.door_confidence = best.confidence
                state.door_was_close = bool(close)
            return (_norm(best.label), best.confidence) if close else None
        if (state.door_seen_at is not None
                and 0 <= (now - evidence.captured_at).total_seconds() <= 5
                and 0 <= (evidence.captured_at - state.door_seen_at).total_seconds() <= 3
                and (state.door_was_close or self._large_wall_confidence(evidence) is not None)):
            return "door", state.door_confidence
        return None

    def _emit(
        self,
        state: _SessionState,
        evidence: FrameEvidence,
        candidates: list[tuple[AlertType, str, str, float, bool, bool]],
        now: datetime,
    ) -> list[AlertEvent]:
        emitted: list[AlertEvent] = []
        for alert_type, key, display, conf, announce, confident in candidates:
            dedup_key = f"{alert_type}:{key}"
            last = state.last_alerted.get(dedup_key)
            if last is not None and now - last < timedelta(seconds=self._policy.cooldown_seconds):
                continue
            state.last_alerted[dedup_key] = now
            state.seq += 1
            event = AlertEvent(
                event_id=uuid4(),
                seq=state.seq,
                session_id=evidence.session_id,
                timestamp=now,
                captured_at=evidence.captured_at,
                alert_type=alert_type,
                message=TEMPLATES[(alert_type, confident)].format(value=display),
                spoken_message=_spoken_message(alert_type, confident, display),
                value=display or {"closed_door": "closed door", "wall": "wall"}.get(alert_type),
                frame_id=evidence.frame_id,
                confidence=round(conf, 4),
                dedup_key=dedup_key,
                announce=announce,
            )
            if alert_type == "closed_door" and display == "door":
                event = event.model_copy(update={"message": "Door ahead.", "spoken_message": "Door ahead."})
            state.events.append(event)
            while len(state.events) > self._policy.max_events_per_session:
                state.events.popleft()
            emitted.append(event)
        return emitted

    def _state(self, session_id: UUID) -> _SessionState:
        state = self._sessions.get(session_id)
        if state is None:
            if len(self._sessions) >= self._policy.max_sessions:
                self._sessions.pop(next(iter(self._sessions)))
            state = _SessionState()
            self._sessions[session_id] = state
        return state
