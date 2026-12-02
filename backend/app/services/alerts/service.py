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
from app.services.alerts.change import FrameSignature, FrameTexture, change_score, frame_signature, frame_texture
from app.services.alerts.door import DoorAssessment, DoorPromptScorer, same_box_position
from app.services.alerts.signs import normalized_sign, sign_matches
from app.services.vision.ocr_noise import incidental_ocr_noise

logger = logging.getLogger(__name__)

TEMPLATES: dict[tuple[AlertType, bool], str] = {
    ("proximity", True): "Large {value} in camera view. Distance unknown.",
    ("proximity", False): "Possible large {value} in camera view. Distance unknown.",
    ("closed_door", True): "Closed door detected ahead.",
    ("closed_door", False): "Possible closed door detected ahead.",
    ("wall", True): "Wall close ahead.",
    ("wall", False): "Wall close ahead.",
    ("camera_blocked", True): "Something very close to the camera.",
    ("camera_blocked", False): "Something very close to the camera.",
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
    ("camera_blocked", True): "Something very close to the camera.",
    ("camera_blocked", False): "Something very close to the camera.",
    ("sign", True): "Text: {value}",
    ("sign", False): "Maybe text: {value}",
    ("new_object", True): "{value}.",
    ("new_object", False): "Maybe a {value}.",
}

# Preserve the existing event type; value/wording distinguish an unspecified door.
DOOR_LABELS = frozenset({"door", "closed door", "open door"})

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

# Detector labels that suggest readable text: read the next frames, not every 5 s.
_TEXT_HINT_LABELS = frozenset({"sign", "exit sign", "poster", "paper", "notice", "board", "label", "signboard"})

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
    "motorcycle", "cat", "desk", "stairs", "staircase", "trash can", "pole", "pillar",
    "table", "bus", "truck", "stroller", "wheelchair", "cabinet", "box",
)
OBSTACLE_VOCABULARY = frozenset(DEFAULT_OBSTACLE_LABELS) | {
    "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "ramp", "refrigerator",
}

# Warning policy (user decision, round 2): red banner + sound + vibration ONLY for
# the camera almost touching something, a wall close ahead, and a closed (or
# unknown-state) door close ahead. Every other event (chair, couch, bed, TV,
# person, open door, signs, new objects...) is information at most.
DEFAULT_WARNING_CLASSES = ("wall", "door", "closed door", "camera_blocked")
WARNING_CLASS_VOCABULARY = frozenset(DEFAULT_WARNING_CLASSES)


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
    # Only box area controls the warning gate; legacy height is ignored.
    door_min_area: float = 0.35
    door_min_height: float = 0.7
    wall_min_area: float = 0.40
    wall_min_confidence: float = 0.35
    door_info_min_area: float = 0.08
    sign_min_confidence: float = 0.5
    door_state_min_margin: float = 0.03
    door_state_strong_margin: float = 0.08
    warning_classes: tuple[str, ...] = DEFAULT_WARNING_CLASSES
    # Camera blocked (lens almost touching a surface): a flat frame (low thumbnail
    # contrast AND few edges) that is also very unsharp, for about a second.
    # Calibrated from phone logs: vision_sharpness median 0.01-0.35 in normal
    # (also dim) scenes, 0.0004-0.0015 when dark/blocked. Darkness alone never counts.
    blocked_max_sharpness: float = 0.004
    blocked_max_edge_density: float = 0.03
    blocked_max_contrast: float = 12.0
    blocked_min_seconds: float = 0.8
    # Large-box memory: a door/wall box that was large and growing within the last
    # memory_seconds, then vanished while the frame turned flat/unsharp.
    memory_seconds: float = 2.5
    memory_min_area: float = 0.15
    # A flat paper sign must never be called a wall: a sign keyword in this frame or
    # in the last sign_wall_suppress_seconds suppresses the wall candidate, and a
    # current-frame wall waits for OCR on that frame (at most wall_ocr_wait_seconds).
    sign_wall_suppress_seconds: float = 4.0
    wall_ocr_wait_seconds: float = 4.0
    ocr_boost_seconds: float = 6.0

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
        if not 0 <= self.wall_min_confidence <= 1:
            raise ValueError("wall confidence threshold must be between 0 and 1")
        if not 0 <= self.door_info_min_area <= 1:
            raise ValueError("door information area must be between 0 and 1")
        if not 0 <= self.sign_min_confidence <= 1:
            raise ValueError("sign confidence threshold must be between 0 and 1")
        if not 0 <= self.door_state_min_margin <= 2:
            raise ValueError("door state margin must be between 0 and 2")
        if not (0 <= self.blocked_max_sharpness <= 1 and 0 <= self.blocked_max_edge_density <= 1
                and 0 <= self.blocked_max_contrast <= 255 and 0 <= self.blocked_min_seconds <= 10):
            raise ValueError("invalid camera-blocked thresholds")
        if not (0 < self.memory_seconds <= 10 and 0 <= self.memory_min_area <= 1):
            raise ValueError("invalid large-box memory settings")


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
    last_large_at: datetime | None = None
    last_large_confidence: float = 0.0
    door_crops: deque = field(default_factory=lambda: deque(maxlen=8))
    # (captured_at, "door"|"wall", area, confidence, door state) of recent boxes.
    box_history: deque = field(default_factory=lambda: deque(maxlen=12))
    blocked_since: datetime | None = None
    blocked_last: datetime | None = None
    blocked_frames: int = 0
    last_sign_at: datetime | None = None
    ocr_configured: bool | None = None
    wall_deferred_since: datetime | None = None
    ocr_wanted_until: datetime | None = None
    boost_signs: set = field(default_factory=set)  # sign keys that already got a burst
    boost_misses: int = 0  # OCR passes on a wall-like view that read no text


class ProactiveAlertService:
    def __init__(
        self,
        policy: AlertPolicy | None = None,
        *,
        clock: Callable[[], datetime] = utc_now,
        clip_text_encoder: object | None = None,
        crop_inference: Callable | None = None,
        calibration_dir: str | None = None,
    ) -> None:
        self._policy = policy or AlertPolicy()
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: dict[UUID, _SessionState] = {}
        self._door_scorer = DoorPromptScorer(clip_text_encoder, min_margin=self._policy.door_state_min_margin,
            calibration_dir=calibration_dir, strong_margin=self._policy.door_state_strong_margin,
            ) if clip_text_encoder is not None else None
        self._crop_inference = crop_inference or (lambda fn: fn())
        self._sign_terms = tuple((normalized_sign(term), term) for term in self._policy.sign_terms if normalized_sign(term))
        self._obstacle_labels = {_norm(label) for label in self._policy.obstacle_labels} & OBSTACLE_VOCABULARY
        self._warning_classes = {_norm(label) for label in self._policy.warning_classes} & WARNING_CLASS_VOCABULARY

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
        should_continue: Callable[[], bool] | None = None,
    ) -> list[AlertEvent]:
        """Compare a stored frame with the session's previous one; return new alerts."""
        if self._policy.proximity_only:
            return self.observe_proximity(evidence)
        proximity_events = self.observe_proximity(evidence)
        p = self._policy
        texts = self._usable(((line.text, line.confidence) for line in evidence.ocr_lines
            if not incidental_ocr_noise(line.text))) if not detection_only else {}
        labels = self._usable(((d.label, d.confidence) for d in evidence.detections))
        signs = self._signs(evidence) if not detection_only else {}
        signature = None
        if preview_rgb is not None:
            try:
                signature = frame_signature(*preview_rgb)
            except ValueError:
                signature = None
        texture = None
        if preview_rgb is not None:
            try:
                texture = frame_texture(*preview_rgb)
            except ValueError:
                texture = None
        now = self._clock()
        door = self._assess_door(evidence, preview_rgb, should_continue)
        if should_continue is not None and not should_continue():
            return []

        with self._lock:
            state = self._state(evidence.session_id)
            candidates: list[tuple[AlertType, str, str, float, bool, bool]] = []
            options: dict[str, dict] = {}
            for key, (display, conf) in signs.items():
                candidates.append(("sign", key, display, conf, True, True))
            if door is not None:
                detection, assessment = door
                close = self._door_is_close(detection.bbox)
                # Only the crop classifier decides "open"; detector wording never does,
                # so a close door of unknown state stays a warning (user policy).
                warning = close and assessment.state != "open"
                label = {"closed": "closed door", "open": "open door", "unsure": "door"}[assessment.state]
                key = "closed" if warning else "information"
                candidates.append(("closed_door", key, label, detection.confidence, True, True))
                phrase = {"closed": "Closed door ahead.", "open": "Open door ahead.", "unsure": "Door ahead."}[assessment.state]
                options[f"closed_door:{key}"] = {"severity": "warning" if warning else "information",
                    "uncertain": assessment.uncertain, "message": phrase, "spoken_message": phrase}
            self._note_text_signals(state, evidence, signs, now)
            wall_confidence = self._large_wall_confidence(evidence)
            wall_gate = self._wall_gate(state, evidence, signs, wall_confidence)
            if wall_confidence is not None and wall_gate == "allowed":
                candidates.append(("wall", "large", "", wall_confidence, True, True))
            self._observe_large_box(state, evidence, now)
            quality = set(evidence.provenance.quality_issues) if evidence.provenance else set()
            sources: dict[str, str] = {}
            if (not evidence.detections and quality & {"image_blurry", "image_too_dark"}
                    and state.last_large_at is not None
                    and 0 <= (now-evidence.captured_at).total_seconds() <= 5
                    and 0 <= (evidence.captured_at-state.last_large_at).total_seconds() <= 3):
                candidates.append(("camera_blocked", "near", "", state.last_large_confidence, True, True))
                sources["camera_blocked:near"] = "recent_large_box"
            sharpness = evidence.provenance.sharpness if evidence.provenance else None
            blocked = self._track_blocked(state, evidence, now, texture, sharpness)
            if blocked["emit"] and "camera_blocked:near" not in sources:
                candidates.append(("camera_blocked", "near", "", 1.0, True, True))
                sources["camera_blocked:near"] = "flat_unsharp_frames"
            memory = self._box_memory(state, evidence, now, door, texture, sharpness, quality)
            if memory.get("candidate") is not None:
                kind, value, confidence = memory.pop("candidate")
                if kind == "wall" and self._recent_sign(state, evidence, signs):
                    memory["reason"] = "wall_memory_suppressed_by_sign"
                elif kind == "wall" and not any(c[0] == "wall" for c in candidates):
                    candidates.append(("wall", "large", "", confidence, True, True))
                    sources["wall:large"] = "large_box_memory"
                elif kind == "door" and "closed_door:closed" not in options:
                    candidates = [c for c in candidates if c[0] != "closed_door"]
                    candidates.append(("closed_door", "closed", value, confidence, True, True))
                    phrase = "Closed door ahead." if value == "closed door" else "Door ahead."
                    options["closed_door:closed"] = {"severity": "warning", "uncertain": True,
                        "message": phrase, "spoken_message": phrase}
                    sources["closed_door:closed"] = "large_box_memory"
            if state.baseline_set and not detection_only:
                for key, (display, conf) in texts.items():
                    if key not in state.texts and not any(sign_matches(display, sign_key) for sign_key in signs):
                        candidates.append(("new_text", key, display, conf, False, conf >= p.min_confidence))
                for key, (display, conf) in labels.items():
                    if key not in ("wall", *DOOR_LABELS) and key not in state.labels:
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

            emitted = self._emit(state, evidence, candidates, now, options=options) if state.enabled else []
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
                    "wall_confidence_pass": d.confidence >= p.wall_min_confidence,
                    "wall_size_pass": (d.bbox.x_max-d.bbox.x_min)*(d.bbox.y_max-d.bbox.y_min) >= p.wall_min_area,
                    "warning_label": _norm(d.label) in {"door", "closed door", "wall"} | self._obstacle_labels,
                    } for d in evidence.detections],
                "sign_keywords": list(signs),
                "wall_gate": wall_gate,
                "ocr_status": evidence.provenance.ocr.status if evidence.provenance else None,
                "ocr_boost": state.ocr_wanted_until is not None and now < state.ocr_wanted_until,
                "door_state": door[1].state if door else None,
                "door_crop_margin": door[1].margin if door else None,
                "sign_checks": [{"keyword": term, "confidence": line.confidence,
                    "confidence_pass": line.confidence >= p.sign_min_confidence}
                    for line in evidence.ocr_lines for key, term in self._sign_terms
                    if sign_matches(line.text, key)],
                "large_box_memory_age_seconds": (evidence.captured_at-state.last_large_at).total_seconds()
                    if state.last_large_at is not None else None,
                "quality_issues": sorted(quality),
                "sharpness": sharpness,
                "texture": None if texture is None else {"contrast": texture.contrast,
                    "edge_density": texture.edge_density, "brightness": texture.brightness},
                "camera_blocked": {key: blocked[key] for key in ("flat", "frames", "seconds", "reason")},
                "box_memory": memory,
                "candidates": [{"type": c[0], "confidence": c[3],
                    "source": sources.get(f"{c[0]}:{c[1]}", "current_frame"),
                    "severity": next((e.severity for e in emitted if e.dedup_key == f"{c[0]}:{c[1]}"), None),
                    "decision": "emitted" if any(e.dedup_key == f"{c[0]}:{c[1]}" for e in emitted)
                    else "cooldown" if state.enabled else "disabled"} for c in candidates],
                "emitted": [e.alert_type for e in proximity_events + emitted],
            }
            logger.debug("proactive_alert_frame %s", json.dumps(trace, ensure_ascii=False))
            return proximity_events + emitted

    def observe_door(self, evidence: FrameEvidence, *, preview_rgb=None) -> list[AlertEvent]:
        """Evaluate fresh warnings while citing the retained near-duplicate frame."""
        if self._policy.proximity_only:
            return self.observe_proximity(evidence)
        return self.observe(evidence, preview_rgb=preview_rgb)

    def observe_detection(self, evidence: FrameEvidence, *, preview_rgb=None, should_continue=None) -> list[AlertEvent]:
        """Publish door/wall/occupancy warnings before slow OCR or embedding."""
        return self.observe(evidence, preview_rgb=preview_rgb, detection_only=True, should_continue=should_continue)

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

    def _observe_large_box(self, state, evidence, now):
        if (not 0 <= (now-evidence.captured_at).total_seconds() <= 5
                or evidence.provenance is None or evidence.provenance.detection.status != "ok"):
            return
        large_doors = [d.confidence for d in evidence.detections if _norm(d.label) in DOOR_LABELS
            and d.confidence >= self._policy.detector_closed_door_min_confidence
            and self._door_is_close(d.bbox)]
        wall = self._large_wall_confidence(evidence)
        confidences = large_doors + ([wall] if wall is not None else [])
        if confidences:
            if state.last_large_at is None or evidence.captured_at > state.last_large_at:
                state.last_large_at = evidence.captured_at
                state.last_large_confidence = max(confidences)

    def wants_ocr(self, session_id: UUID) -> bool:
        """True while a sign is likely in view: read every sampled frame, not every 5 s."""
        with self._lock:
            state = self._sessions.get(session_id)
            return bool(state is not None and state.enabled and state.ocr_wanted_until is not None
                        and self._clock() < state.ocr_wanted_until)

    def _note_text_signals(self, state, evidence, signs, now) -> None:
        provenance = evidence.provenance
        if provenance is not None and provenance.ocr.issue != "analysis_pending":
            state.ocr_configured = provenance.ocr.provider != "none"
        if signs:
            state.last_sign_at = evidence.captured_at
        # A short burst of OCR, not a permanent one: a new sign keyword starts one;
        # a wall-like box keeps it only until two OCR passes in a row read no text.
        text_like = any(
            _norm(d.label) in _TEXT_HINT_LABELS
            or (_norm(d.label) == "wall" and (d.bbox.x_max - d.bbox.x_min) * (d.bbox.y_max - d.bbox.y_min) >= 0.2)
            for d in evidence.detections)
        ocr_ran = provenance is not None and provenance.ocr.status == "ok"
        if not text_like and not signs:
            state.boost_misses = 0
        elif ocr_ran and not evidence.ocr_lines:
            state.boost_misses += 1
        elif evidence.ocr_lines:
            state.boost_misses = 0
        new_sign = bool(set(signs) - state.boost_signs)
        if ocr_ran:
            state.boost_signs = set(signs)
        if new_sign or (text_like and not signs and state.boost_misses < 2):
            state.ocr_wanted_until = now + timedelta(seconds=self._policy.ocr_boost_seconds)

    def _recent_sign(self, state, evidence, signs) -> bool:
        if signs:
            return True
        last = state.last_sign_at
        return last is not None and 0 <= (evidence.captured_at - last).total_seconds() <= self._policy.sign_wall_suppress_seconds

    def _wall_gate(self, state, evidence, signs, wall_confidence) -> str | None:
        """'allowed', or why a current-frame wall candidate is held back (logged)."""
        if wall_confidence is None:
            state.wall_deferred_since = None
            return None
        if signs:
            return "suppressed_sign_in_frame"
        if self._recent_sign(state, evidence, signs):
            return "suppressed_recent_sign"
        provenance = evidence.provenance
        ocr_ran = provenance is not None and provenance.ocr.status == "ok"
        if ocr_ran or state.ocr_configured is False:
            state.wall_deferred_since = None
            return "allowed"
        if state.wall_deferred_since is None:
            state.wall_deferred_since = evidence.captured_at
        waited = (evidence.captured_at - state.wall_deferred_since).total_seconds()
        if waited >= self._policy.wall_ocr_wait_seconds:
            return "allowed"  # OCR is not producing results: never silence a real wall for long
        return "waiting_for_ocr"

    def is_flat(self, texture: FrameTexture | None, sharpness: float | None) -> bool | None:
        """Lens-against-a-surface look: flat AND unsharp. None when not measurable.

        A dim room keeps edges and contrast in the averaged thumbnail, so darkness
        alone (low brightness) never makes a frame flat.
        """
        if texture is None or sharpness is None:
            return None
        p = self._policy
        return (texture.edge_density <= p.blocked_max_edge_density
                and texture.contrast <= p.blocked_max_contrast
                and sharpness <= p.blocked_max_sharpness)

    def _track_blocked(self, state, evidence, now, texture, sharpness) -> dict:
        info = {"flat": None, "frames": state.blocked_frames, "seconds": None, "reason": None, "emit": False}
        age = (now - evidence.captured_at).total_seconds()
        flat = self.is_flat(texture, sharpness)
        info["flat"] = flat
        if not 0 <= age <= 5:
            info["reason"] = "stale_capture"
            return info
        if flat is None:
            info["reason"] = "not_measurable"
            return info
        if flat and (evidence.detections or evidence.ocr_lines):
            # Something was recognised in this frame, so the lens is not covered.
            flat = False
            info["flat"] = False
        if not flat:
            state.blocked_since = state.blocked_last = None
            state.blocked_frames = 0
            info.update(frames=0, reason="textured_frame")
            return info
        if state.blocked_last is None or evidence.captured_at > state.blocked_last:
            if state.blocked_since is None or (evidence.captured_at - state.blocked_last).total_seconds() > 3:
                state.blocked_since, state.blocked_frames = evidence.captured_at, 0
            state.blocked_frames += 1
            state.blocked_last = evidence.captured_at
        seconds = (evidence.captured_at - state.blocked_since).total_seconds()
        info.update(frames=state.blocked_frames, seconds=round(seconds, 3))
        if state.blocked_frames >= 2 and seconds >= self._policy.blocked_min_seconds:
            info.update(emit=True, reason="flat_for_long_enough")
        else:
            info["reason"] = "waiting_for_sustained_flat_frames"
        return info

    def _box_memory(self, state, evidence, now, door, texture, sharpness, quality) -> dict:
        """Remember recent door/wall boxes; warn once when a growing one vanishes into a flat frame."""
        p = self._policy
        info: dict = {"entries": 0, "reason": None}
        provenance = evidence.provenance
        if not 0 <= (now - evidence.captured_at).total_seconds() <= 5:
            info["reason"] = "stale_capture"
            return info
        if provenance is None or provenance.detection.status != "ok":
            info["reason"] = "detection_not_ok"
            return info
        current = []
        for detection in evidence.detections:
            label = _norm(detection.label)
            box = detection.bbox
            area = (box.x_max - box.x_min) * (box.y_max - box.y_min)
            if label in DOOR_LABELS and detection.confidence >= p.detector_closed_door_min_confidence:
                door_state = door[1].state if door is not None and door[0] is detection else "unsure"
                current.append((evidence.captured_at, "door", area, detection.confidence, door_state))
            elif label == "wall" and detection.confidence >= p.wall_min_confidence:
                current.append((evidence.captured_at, "wall", area, detection.confidence, None))
        recent = [e for e in state.box_history
                  if 0 <= (evidence.captured_at - e[0]).total_seconds() <= p.memory_seconds]
        info["entries"] = len(recent)
        if current:
            known = {(e[0], e[1], e[2]) for e in state.box_history}
            state.box_history.extend(e for e in current if (e[0], e[1], e[2]) not in known)
            info["reason"] = "box_visible"
            return info
        if not recent:
            info["reason"] = "no_recent_box"
            return info
        flat = self.is_flat(texture, sharpness)
        low_texture = (bool(flat)
                       or (texture is not None and texture.edge_density <= 2 * p.blocked_max_edge_density)
                       or (sharpness is not None and sharpness <= 1.5 * p.blocked_max_sharpness)
                       or bool(quality & {"image_blurry", "image_too_dark"}))
        latest = max(recent, key=lambda e: e[0])
        same_kind = sorted((e for e in recent if e[1] == latest[1]), key=lambda e: e[0])
        growing = ((len(same_kind) >= 2 and latest[2] >= same_kind[0][2] * 1.05)
                   or latest[2] >= 0.7 * p.door_min_area)
        info.update(kind=latest[1], area=round(latest[2], 4), growing=growing, low_texture=low_texture,
                    age_seconds=round((evidence.captured_at - latest[0]).total_seconds(), 3))
        if not low_texture:
            info["reason"] = "frame_still_textured"
        elif latest[2] < p.memory_min_area:
            info["reason"] = "box_too_small"
        elif not growing:
            info["reason"] = "box_not_growing"
        elif latest[1] == "door" and latest[4] == "open":
            info["reason"] = "door_was_open"
        else:
            state.box_history.clear()  # one warning per sighting; cooldown still applies
            value = "closed door" if latest[1] == "door" and latest[4] == "closed" else latest[1]
            info["reason"] = "memory_used"
            info["candidate"] = (latest[1], value, latest[3])
        return info

    def _assess_door(self, evidence: FrameEvidence, preview_rgb, should_continue=None):
        if evidence.provenance is None or evidence.provenance.detection.status != "ok":
            return None
        doors = [d for d in evidence.detections if _norm(d.label) in DOOR_LABELS
                 and d.confidence >= self._policy.detector_closed_door_min_confidence]
        if not doors:
            return None
        assessed = []
        for detection in doors:
            box = detection.bbox
            position = (box.x_min, box.y_min, box.x_max, box.y_max)
            with self._lock:
                state = self._state(evidence.session_id)
                cached = next((result for captured, prior, result in reversed(state.door_crops)
                    if 0 <= (evidence.captured_at-captured).total_seconds() <= 3
                    and 0 <= (self._clock()-captured).total_seconds() <= 3
                    and same_box_position(prior, position)), None)
            assessment = cached or DoorAssessment("unsure")
            if cached is None and self._door_scorer is not None and preview_rgb is not None:
                try:
                    assessment = self._crop_inference(lambda: self._door_scorer.classify_crop(preview_rgb, box, "door"))
                except Exception as exc:  # noqa: BLE001 - no detector-wording fallback
                    logger.debug("door_crop_unavailable reason=%s", type(exc).__name__)
                if should_continue is not None and not should_continue():
                    return None
                with self._lock:
                    self._state(evidence.session_id).door_crops.append((evidence.captured_at, position, assessment))
            assessed.append((detection, assessment))
        eligible = [pair for pair in assessed if self._door_is_close(pair[0].bbox) or
            (pair[0].bbox.x_max-pair[0].bbox.x_min)*(pair[0].bbox.y_max-pair[0].bbox.y_min)
            >= self._policy.door_info_min_area]
        return max(eligible, default=None, key=lambda pair: (self._door_is_close(pair[0].bbox) and pair[1].state != "open",
            self._door_is_close(pair[0].bbox),
            (pair[0].bbox.x_max-pair[0].bbox.x_min)*(pair[0].bbox.y_max-pair[0].bbox.y_min)))

    def door_assessment(self, session_id, captured_at, bbox):
        """Read the warning classifier result; never infer state from a label."""
        position = (bbox.x_min, bbox.y_min, bbox.x_max, bbox.y_max)
        with self._lock:
            state = self._sessions.get(session_id)
            if state is not None:
                for captured, prior, result in reversed(state.door_crops):
                    if (0 <= (captured_at-captured).total_seconds() <= 3
                            and 0 <= (self._clock()-captured).total_seconds() <= 3
                            and same_box_position(prior, position)):
                        return result
        return DoorAssessment("unsure")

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
            if incidental_ocr_noise(line.text) or line.confidence < self._policy.sign_min_confidence:
                continue
            for key, term in self._sign_terms:
                if sign_matches(line.text, key):
                    previous = found.get(key)
                    if previous is None or line.confidence > previous[1]:
                        found[key] = (term, float(line.confidence))
        return found

    def _large_wall_confidence(self, evidence: FrameEvidence) -> float | None:
        candidates = [
            detection.confidence
            for detection in evidence.detections
            if _norm(detection.label) == "wall"
            and (detection.bbox.x_max - detection.bbox.x_min)
            * (detection.bbox.y_max - detection.bbox.y_min)
            >= self._policy.wall_min_area
            and detection.confidence >= self._policy.wall_min_confidence
        ]
        return max(candidates, default=None)

    def _door_is_close(self, bbox) -> bool:
        width = bbox.x_max - bbox.x_min
        height = bbox.y_max - bbox.y_min
        return width * height >= self._policy.door_min_area

    def warning_allowed(self, alert_type: str, value: str | None) -> bool:
        """Only allow-listed hazards may be red warnings; everything else is information."""
        if alert_type == "camera_blocked":
            return "camera_blocked" in self._warning_classes
        if alert_type == "wall":
            return "wall" in self._warning_classes
        if alert_type == "closed_door":
            # "door" = state unknown; an open door is never a warning.
            return _norm(value or "") in self._warning_classes & {"door", "closed door"}
        return False

    def _emit(
        self,
        state: _SessionState,
        evidence: FrameEvidence,
        candidates: list[tuple[AlertType, str, str, float, bool, bool]],
        now: datetime,
        *, options: dict[str, dict] | None = None,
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
            if options and dedup_key in options:
                event = event.model_copy(update=options[dedup_key])
            if event.severity == "warning" and not self.warning_allowed(alert_type, display):
                event = event.model_copy(update={"severity": "information"})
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
