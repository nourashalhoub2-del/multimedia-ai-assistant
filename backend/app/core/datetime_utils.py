"""UTC datetime validation for API and storage boundaries."""

from __future__ import annotations

from datetime import datetime, timezone


def require_utc_aware(dt: datetime) -> datetime:
    """Reject naive datetimes; normalize to UTC with tzinfo set."""
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        raise ValueError("datetime must be timezone-aware (UTC)")
    normalized = dt.astimezone(timezone.utc)
    return normalized.replace(tzinfo=timezone.utc)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)
