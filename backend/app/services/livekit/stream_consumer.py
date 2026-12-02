"""Orchestrates a single publisher video track → ``LiveKitFrameSampler``."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from app.services.livekit.frame_sampler import (
    LiveKitFrameSampler,
    StreamSubscription,
    VideoTrackSource,
)

logger = logging.getLogger(__name__)


@dataclass
class ActiveStream:
    subscription: StreamSubscription
    source: VideoTrackSource


class LiveKitStreamConsumer:
    """One consented live stream (reconnect = detach then attach with a fresh bind)."""

    def __init__(self, sampler: LiveKitFrameSampler) -> None:
        self._sampler = sampler
        self._active: ActiveStream | None = None

    @property
    def active(self) -> ActiveStream | None:
        return self._active

    def attach(
        self,
        *,
        room_name: str,
        participant_identity: str,
        source: VideoTrackSource,
    ) -> StreamSubscription:
        if self._active is not None:
            self.detach()
        subscription = self._sampler.bind_subscription(room_name, participant_identity)

        def _sink(packet):  # noqa: ANN001 - callback for VideoTrackSource
            self._sampler.on_video_frame(subscription, packet)

        start_async = getattr(source, "start_async", None)
        if callable(start_async):
            start_async(lambda packet: self._sampler.on_video_frame_async(subscription, packet))
        else:
            source.start(_sink)
        self._active = ActiveStream(subscription=subscription, source=source)
        return subscription

    def detach(self) -> None:
        if self._active is None:
            return
        try:
            self._active.source.stop()
        finally:
            self._sampler.unbind(self._active.subscription.session_id)
            self._active = None
