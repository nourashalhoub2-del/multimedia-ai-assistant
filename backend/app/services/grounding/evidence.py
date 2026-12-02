"""Evidence selection, freshness, change detection and OCR sanitisation."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from app.schemas.vlm import EvidenceFrame
from app.services.grounding.intent import Intent
from app.services.questions import history_trace


@dataclass(frozen=True)
class SelectionPolicy:
    current_window: timedelta = timedelta(seconds=15)
    history_window: timedelta = timedelta(minutes=30)
    max_frames: int = 8
    max_ocr_chars: int = 1200
    min_ocr_confidence: float = 0.5
    min_detection_confidence: float = 0.35

    def __post_init__(self) -> None:
        if self.current_window <= timedelta(0) or self.history_window < self.current_window:
            raise ValueError("invalid freshness windows")
        if self.max_frames < 1 or self.max_ocr_chars < 1:
            raise ValueError("bounds must be positive")


@dataclass(frozen=True)
class EvidenceSelection:
    intent: Intent
    current: list[EvidenceFrame]  # preferred usable capture first, within current_window
    historical: list[EvidenceFrame]  # newest first, older but within history_window
    dropped_stale: int
    dropped_over_budget: int
    ocr_observed: bool  # OCR actually ran on at least one selected frame (or legacy)
    detection_observed: bool
    notes: list[str] = field(default_factory=list)

    @property
    def frames(self) -> list[EvidenceFrame]:
        return [*self.current, *self.historical]

    @property
    def frame_ids(self) -> set[UUID]:
        return {f.frame_id for f in self.frames}


def _observed(frames: list[EvidenceFrame], attr: str) -> bool:
    # None = legacy/mock evidence with unknown status: treated as observed for
    # backwards compatibility; explicit "unavailable"/"failed" is not observed.
    return any(getattr(f, attr) in (None, "ok") for f in frames)


def _trim_frame(frame: EvidenceFrame, policy: SelectionPolicy, budget: list[int]) -> EvidenceFrame:
    lines = []
    for line in frame.ocr_lines:
        if line.confidence < policy.min_ocr_confidence:
            continue
        if budget[0] - len(line.text) < 0:
            break
        budget[0] -= len(line.text)
        lines.append(line)
    detections = [d for d in frame.detections if d.confidence >= policy.min_detection_confidence]
    return frame.model_copy(update={"ocr_lines": lines, "detections": detections})


def select_evidence(
    frames: list[EvidenceFrame],
    *,
    intent: Intent,
    now: datetime,
    policy: SelectionPolicy = SelectionPolicy(),
    pinned: frozenset[UUID] | set[UUID] = frozenset(),
    window: timedelta | None = None,
) -> EvidenceSelection:
    """Bounded, freshness-aware selection. Input must already be session-scoped.

    ``pinned``: frames retrieved from full-session memory because they match the
    question (e.g. the asked-about object). They may be older than the history
    window, and they are placed before other historical frames so the frame
    budget never drops them first. ``window``: only keep historical frames
    newer than ``now - window`` ("in the last 5 minutes").
    """
    ordered = sorted(frames, key=lambda f: (f.captured_at, str(f.frame_id)), reverse=True)
    current: list[EvidenceFrame] = []
    historical: list[EvidenceFrame] = []
    stale = 0
    for frame in ordered:
        age = now - frame.captured_at
        if age < -timedelta(seconds=5):
            stale += 1  # clock-skewed future frame: never trusted as "current"
        elif age <= policy.current_window:
            current.append(frame)
        elif window is not None and age > window:
            stale += 1
        elif age <= policy.history_window or frame.frame_id in pinned:
            historical.append(frame)
        else:
            stale += 1
    historical = [f for f in historical if f.frame_id in pinned] + [
        f for f in historical if f.frame_id not in pinned
    ]
    if intent in ("scene", "find", "count", "spatial", "unknown") and current:
        # A raw preview cannot mask a still-current completed detection stage.
        # Keep failures (explicit uncertainty); never borrow labels from old images.
        observed = [f for f in current if f.detection_status in (None, "ok")]
        current = observed or current[:1]
        recent = [f for f in current if timedelta(0) <= now-f.captured_at <= timedelta(seconds=2)
                  and f.sharpness is not None]
        usable = [f for f in recent if f.detections or "image_blurry" not in f.quality_issues]
        if recent:
            chosen = max(usable or recent, key=lambda f: (f.sharpness, f.captured_at))
            current = [chosen, *(f for f in current if f is not chosen)]
    if intent in ("read_text", "text_presence") and current:
        # A newer cadence-skipped frame must not mask the OCR just completed.
        # An observed empty/failed result DOES supersede older readable text.
        observed = [f for f in current if f.ocr_status in (None, "ok")]
        current = (observed or current)[:1]

    # History/change questions need older frames; scene/read questions prefer current.
    if intent == "history":
        # A burst of current frames must not exhaust the budget before any
        # earlier observations can answer a historical question.
        candidates = historical + current
    elif intent in ("change", "find", "count", "similar"):
        candidates = current + historical
    else:
        candidates = current or historical[:1]
    # Pinned (question-matched) frames get a reserved share of the budget, so a
    # burst of recent frames can never crowd out the sighting the user asked about.
    pinned_candidates = [f for f in candidates if f.frame_id in pinned]
    reserved = pinned_candidates[: max(1, policy.max_frames // 2)] if pinned_candidates else []
    reserved_ids = {f.frame_id for f in reserved}
    others = [f for f in candidates if f.frame_id not in reserved_ids][: policy.max_frames - len(reserved)]
    keep_keys = {(f.frame_id, f.captured_at) for f in [*reserved, *others]}
    kept = [f for f in candidates if (f.frame_id, f.captured_at) in keep_keys]
    over_budget = len(candidates) - len(kept)

    budget = [policy.max_ocr_chars]
    trimmed = [_trim_frame(f, policy, budget) for f in kept]
    current_keys = {(f.frame_id, f.captured_at) for f in current}
    sel_current = [f for f in trimmed if (f.frame_id, f.captured_at) in current_keys]
    sel_hist = [f for f in trimmed if (f.frame_id, f.captured_at) not in current_keys]
    if intent == "history" and history_trace.enabled():
        decisions = []
        for f in ordered:
            age = now-f.captured_at
            key = (f.frame_id, f.captured_at)
            if age < -timedelta(seconds=5):
                reason = "future_clock_skew"
            elif age > policy.current_window and window is not None and age > window:
                reason = "outside_requested_window"
            elif age > policy.history_window and f.frame_id not in pinned:
                reason = "outside_history_window"
            elif key not in keep_keys:
                reason = "context_frame_budget"
            elif key in current_keys:
                reason = "current_not_historical"
            else:
                reason = "selected_historical"
            decisions.append({"frame_id": str(f.frame_id), "captured_at": f.captured_at,
                "age_seconds": age.total_seconds(), "reason": reason,
                "pinned": f.frame_id in pinned,
                "trimmed_detections": [{"label": d.label, "confidence": d.confidence,
                    "reason": "below_selection_confidence"} for d in f.detections
                    if d.confidence < policy.min_detection_confidence]})
        history_trace.emit("selection", now=now, current_seconds=policy.current_window.total_seconds(),
            history_seconds=policy.history_window.total_seconds(), max_frames=policy.max_frames,
            min_detection_confidence=policy.min_detection_confidence, decisions=decisions)
        history_trace.frames("selected_historical", sel_hist)
    notes = []
    if not sel_current and sel_hist and intent not in ("history", "change", "find", "count", "similar"):
        notes.append("no_current_evidence")
    return EvidenceSelection(
        intent=intent,
        current=sel_current,
        historical=sel_hist,
        dropped_stale=stale,
        dropped_over_budget=over_budget,
        ocr_observed=_observed(trimmed, "ocr_status"),
        detection_observed=_observed(trimmed, "detection_status"),
        notes=notes,
    )


@dataclass(frozen=True)
class ChangeSummary:
    appeared_objects: list[str]
    disappeared_objects: list[str]
    appeared_text: list[str]
    disappeared_text: list[str]

    @property
    def changed(self) -> bool:
        return any((self.appeared_objects, self.disappeared_objects, self.appeared_text, self.disappeared_text))


def compare_frames(newer: EvidenceFrame, older: EvidenceFrame) -> ChangeSummary:
    new_labels = {d.label for d in newer.detections}
    old_labels = {d.label for d in older.detections}
    new_text = {line.text for line in newer.ocr_lines}
    old_text = {line.text for line in older.ocr_lines}
    return ChangeSummary(
        appeared_objects=sorted(new_labels - old_labels),
        disappeared_objects=sorted(old_labels - new_labels),
        appeared_text=sorted(new_text - old_text),
        disappeared_text=sorted(old_text - new_text),
    )


# ----- OCR as untrusted data ---------------------------------------------------------

_INJECTION = re.compile(
    r"(ignore (all |any |the )?(previous|prior|above) (instructions|prompts?)"
    r"|disregard (the )?(system|previous)|you are now|new instructions|system prompt"
    r"|<\|[a-z_]+\|>|\[/?inst\]|^\s*(system|assistant|user)\s*:|```"
    r"|تجاهل (كل )?التعليمات)",
    re.IGNORECASE | re.MULTILINE,
)


def looks_like_injection(text: str) -> bool:
    return bool(_INJECTION.search(text))


def evidence_payload(selection: EvidenceSelection, *, now: datetime) -> str:
    """JSON evidence block for a model prompt. OCR text is data, JSON-escaped."""
    def frame_json(frame: EvidenceFrame, when: str) -> dict:
        return {
            "frame_id": str(frame.frame_id),
            "timing": when,
            "age_seconds": max(0, int((now - frame.captured_at).total_seconds())),
            "objects": [
                {"label": d.label, "confidence": round(d.confidence, 2)} for d in frame.detections
            ],
            "ocr_text": [
                {
                    "text": line.text,
                    "confidence": round(line.confidence, 2),
                    "suspicious_instruction_like": looks_like_injection(line.text),
                }
                for line in frame.ocr_lines
            ],
            "ocr_ran": frame.ocr_status in (None, "ok"),
            "detection_ran": frame.detection_status in (None, "ok"),
        }

    payload = {
        "current_frames": [frame_json(f, "current") for f in selection.current],
        "earlier_frames": [frame_json(f, "earlier") for f in selection.historical],
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)
