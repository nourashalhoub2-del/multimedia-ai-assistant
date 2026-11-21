"""LiveKit RTC video track → ``VideoTrackSource`` adapter (Task 27)."""

from __future__ import annotations

import asyncio
import io
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

from PIL import Image

from app.core.datetime_utils import utc_now
from app.services.livekit.frame_sampler import VideoFramePacket, VideoTrackSource

logger = logging.getLogger(__name__)

# The sampler analyses at most ~1 frame/s, but the phone publishes ~24 fps. Converting and
# JPEG-encoding every frame starves the CPU, overflows the native WebRTC queue and makes the
# analysed frame several seconds old. Only encode a frame every this many seconds; the rest
# are drained cheaply so the next encoded frame is always the newest one.
DEFAULT_MIN_EMIT_INTERVAL_S = 0.5


class RtcVideoTrackSource(VideoTrackSource):
    """Pushes sampled ``VideoFramePacket``s from a subscribed remote video track."""

    def __init__(
        self,
        *,
        track: Any,
        loop: asyncio.AbstractEventLoop,
        video_stream_factory: Callable[..., Any] | None = None,
        min_emit_interval_s: float = DEFAULT_MIN_EMIT_INTERVAL_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if min_emit_interval_s < 0:
            raise ValueError("min_emit_interval_s must be >= 0")
        self._min_emit_interval_s = min_emit_interval_s
        self._clock = clock
        self._track = track
        self._loop = loop
        self._video_stream_factory = video_stream_factory
        self._stop = threading.Event()
        self._task: asyncio.Task[None] | None = None
        self._sink: Callable[[VideoFramePacket], None] | None = None
        self._stream: Any | None = None

    def start(self, sink: Callable[[VideoFramePacket], None]) -> None:
        self._sink = sink
        self._stop.clear()

        async def _runner() -> None:
            await self._pump_frames()

        def _schedule() -> None:
            self._task = self._loop.create_task(_runner())

        self._loop.call_soon_threadsafe(_schedule)

    def stop(self) -> None:
        self._stop.set()
        if self._task is not None and not self._task.done():

            async def _cancel() -> None:
                self._task.cancel()  # type: ignore[union-attr]
                try:
                    await self._task  # type: ignore[union-attr]
                except asyncio.CancelledError:
                    pass
                if self._stream is not None:
                    try:
                        await self._stream.aclose()
                    except Exception:  # noqa: BLE001
                        logger.debug("rtc video track: stream close failed")
                    finally:
                        self._stream = None

            fut = asyncio.run_coroutine_threadsafe(_cancel(), self._loop)
            try:
                fut.result(timeout=5.0)
            except Exception:  # noqa: BLE001
                logger.debug("rtc video track: stop timed out")
        self._sink = None

    async def _pump_frames(self) -> None:
        from livekit import rtc

        sink = self._sink
        if sink is None:
            return
        factory = self._video_stream_factory or (
            lambda track, loop: rtc.VideoStream.from_track(
                track=track,
                loop=loop,
                format=rtc.VideoBufferType.RGB24,
                capacity=1,
            )
        )
        stream = factory(self._track, self._loop)
        self._stream = stream
        last_emit: float | None = None
        try:
            async for event in stream:
                if self._stop.is_set():
                    break
                now = self._clock()
                if last_emit is not None and now - last_emit < self._min_emit_interval_s:
                    continue  # drain without converting/encoding (cheap)
                packet = _frame_event_to_jpeg_packet(event)
                if packet is not None:
                    last_emit = now
                    sink(packet)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            logger.warning("rtc video track: frame pump stopped unexpectedly")
        finally:
            try:
                await stream.aclose()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None


def _frame_event_to_jpeg_packet(event: Any) -> VideoFramePacket | None:
    from livekit import rtc

    try:
        frame = event.frame
        if frame.type != rtc.VideoBufferType.RGB24:
            rgb = frame.convert(rtc.VideoBufferType.RGB24)
        else:
            rgb = frame
        width, height = rgb.width, rgb.height
        if width <= 0 or height <= 0:
            return None
        image = Image.frombytes("RGB", (width, height), bytes(rgb.data))
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=85)
        payload = buf.getvalue()
        if len(payload) < 16:
            return None
        return VideoFramePacket(
            image_bytes=payload,
            content_type="image/jpeg",
            captured_at=utc_now(),
        )
    except Exception:  # noqa: BLE001
        logger.debug("rtc video track: skipped unreadable frame")
        return None