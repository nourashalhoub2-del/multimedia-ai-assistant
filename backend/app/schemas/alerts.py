"""Bonus B-01 proactive change alerts (PROPOSED API; off by default)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field
from app.core.datetime_utils import utc_now

AlertType = Literal["proximity", "closed_door", "camera_blocked", "wall", "sign", "new_text", "new_object", "scene_change"]


class AlertEvent(BaseModel):
    """One evidence-based change alert. Messages describe evidence only."""

    event_id: UUID
    seq: int = Field(ge=1, description="Per-session increasing number; poll with after_seq.")
    session_id: UUID
    timestamp: datetime
    captured_at: datetime | None = None
    alert_type: AlertType
    message: str
    spoken_message: str | None = None
    value: str | None = None
    frame_id: UUID
    confidence: float = Field(ge=0.0, le=1.0)
    dedup_key: str
    announce: bool = Field(description="Whether the phone may speak this event.")
    severity: Literal["information", "warning"] = "warning"
    uncertain: bool = False


class AlertListResponse(BaseModel):
    server_time: datetime = Field(default_factory=utc_now)
    session_id: UUID
    enabled: bool
    alerts: list[AlertEvent]
    next_after_seq: int = Field(ge=0, description="Pass as after_seq on the next poll.")


class AlertPreferences(BaseModel):
    enabled: bool
