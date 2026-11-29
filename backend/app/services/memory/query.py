"""Observation query model + stable keyset cursors for visual memory.

Ordering is (captured_at, observation_id) in the requested direction, so pages
are stable even when many observations share a timestamp. Cursors are opaque
base64url strings bound to the query direction; a malformed or mismatched
cursor is rejected (``InvalidCursor``), never silently reinterpreted.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal
from uuid import UUID

from app.core.datetime_utils import require_utc_aware
from app.schemas.evidence import FrameEvidence

Order = Literal["desc", "asc"]
MAX_PAGE = 100
MAX_LABELS = 10
MAX_TEXT_QUERY = 100


class InvalidCursor(ValueError):
    pass


class InvalidQuery(ValueError):
    pass


@dataclass(frozen=True)
class ObservationQuery:
    labels: tuple[str, ...] = ()
    text: str | None = None
    since: datetime | None = None  # inclusive
    until: datetime | None = None  # exclusive
    order: Order = "desc"
    limit: int = 20
    cursor: str | None = None
    stored_images_only: bool = False
    has_text: bool = False

    def __post_init__(self) -> None:
        labels = tuple(dict.fromkeys(" ".join(lbl.lower().split()) for lbl in self.labels if lbl and lbl.strip()))
        if len(labels) > MAX_LABELS:
            raise InvalidQuery(f"at most {MAX_LABELS} labels")
        if any(len(lbl) > 64 for lbl in labels):
            raise InvalidQuery("label too long")
        object.__setattr__(self, "labels", labels)
        text = self.text.strip() if self.text else None
        if text is not None and len(text) > MAX_TEXT_QUERY:
            raise InvalidQuery("text query too long")
        object.__setattr__(self, "text", text or None)
        for name in ("since", "until"):
            value = getattr(self, name)
            if value is not None:
                try:
                    require_utc_aware(value)
                except ValueError as exc:
                    raise InvalidQuery(f"{name} must be timezone-aware") from exc
        if self.since and self.until and self.since >= self.until:
            raise InvalidQuery("since must be before until")
        if self.order not in ("desc", "asc"):
            raise InvalidQuery("order must be 'desc' or 'asc'")
        object.__setattr__(self, "limit", max(1, min(int(self.limit), MAX_PAGE)))
        if self.cursor is not None:
            decode_cursor(self.cursor, self.order)  # validate eagerly

    def after(self) -> tuple[datetime, UUID] | None:
        return decode_cursor(self.cursor, self.order) if self.cursor else None


@dataclass(frozen=True)
class ObservationPage:
    observations: list[FrameEvidence] = field(default_factory=list)
    next_cursor: str | None = None
    stored_image_ids: frozenset[UUID] = frozenset()


def encode_cursor(captured_at: datetime, observation_id: UUID, order: Order) -> str:
    raw = f"{order}|{captured_at.isoformat()}|{observation_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decode_cursor(cursor: str, order: Order) -> tuple[datetime, UUID]:
    if not cursor or len(cursor) > 200:
        raise InvalidCursor("invalid cursor")
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        direction, when, ident = raw.split("|")
        captured_at = require_utc_aware(datetime.fromisoformat(when))
        observation_id = UUID(ident)
    except (ValueError, UnicodeDecodeError) as exc:
        raise InvalidCursor("invalid cursor") from exc
    if direction != order:
        raise InvalidCursor("cursor does not match the requested order")
    return captured_at, observation_id


def sort_key(evidence: FrameEvidence) -> tuple[datetime, str]:
    return evidence.captured_at, str(evidence.frame_id)


def matches(evidence: FrameEvidence, query: ObservationQuery) -> bool:
    if query.has_text and not any(line.text.strip() for line in evidence.ocr_lines):
        return False
    if query.since is not None and evidence.captured_at < query.since:
        return False
    if query.until is not None and evidence.captured_at >= query.until:
        return False
    if query.labels and not any(d.label in query.labels for d in evidence.detections):
        return False
    if query.text is not None:
        needle = query.text.casefold()
        if not any(needle in line.text.casefold() for line in evidence.ocr_lines):
            return False
    return True


def paginate(candidates: list[FrameEvidence], query: ObservationQuery) -> ObservationPage:
    """Apply ordering, cursor and limit to already-filtered, session-scoped evidence."""
    desc = query.order == "desc"
    ordered = sorted(candidates, key=sort_key, reverse=desc)
    after = query.after()
    if after is not None:
        key = (after[0], str(after[1]))
        ordered = [e for e in ordered if (sort_key(e) < key if desc else sort_key(e) > key)]
    page = ordered[: query.limit]
    next_cursor = None
    if len(ordered) > query.limit:
        last = page[-1]
        next_cursor = encode_cursor(last.captured_at, last.frame_id, query.order)
    return ObservationPage(page, next_cursor)
