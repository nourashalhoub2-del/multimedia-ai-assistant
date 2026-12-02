"""LiveKit RTC video track → ``VideoTrackSource`` adapter (Task 27)."""

from __future__ import annotations

import asyncio
import io
import inspect
import logging
import threading
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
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
        self._sink: Callable[[VideoFramePacket], None | Awaitable[None]] | None = None
        self._stream: Any | None = None
        self._metrics: dict[str, int | float | None] = {
            "received": 0, "emitted": 0, "skipped_cadence": 0,
            "unreadable": 0, "pump_errors": 0, "delivery_errors": 0,
        }
        self._last_received: float | None = None

    def metrics(self) -> dict:
        return {
            **self._metrics,
            "last_received_age_seconds": (
                self._clock() - self._last_received if self._last_received is not None else None
            ),
            # SDK timestamp is retained for comparison, not assumed to be UTC.
            "captured_at_basis": "backend_receipt_before_encoding",
        }

    def start(self, sink: Callable[[VideoFramePacket], None | Awaitable[None]]) -> None:
        self._sink = sink
        self._stop.clear()

        async def _runner() -> None:
            await self._pump_frames()

        def _schedule() -> None:
            self._task = self._loop.create_task(_runner())

        self._loop.call_soon_threadsafe(_schedule)

    def start_async(self, sink: Callable[[VideoFramePacket], Awaitable[None]]) -> None:
        """Use async admission so consent/SQL waits cannot block the RTC loop."""
        self.start(sink)

    def stop(self) -> None:
        if self._stop.is_set():
            return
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

            try:
                on_delivery_loop = asyncio.get_running_loop() is self._loop
            except RuntimeError:
                on_delivery_loop = False
            if on_delivery_loop:
                # Disconnect handlers run on this loop. Waiting synchronously
                # for its own cancellation coroutine stalls all video/signalling
                # until the five-second timeout instead of completing cleanup.
                self._loop.create_task(_cancel())
            else:
                fut = asyncio.run_coroutine_threadsafe(_cancel(), self._loop)
                try:
                    fut.result(timeout=5.0)
                except Exception:  # noqa: BLE001
                    logger.debug("rtc video track: stop timed out")
        self._sink = None

    async def _pump_frames(self) -> None:
        from livekit import rtc
        first_frame_started = time.monotonic()

        sink = self._sink
        if sink is None:
            return
        factory = self._video_stream_factory or (
            lambda track, loop: rtc.VideoStream.from_track(
                track=track,
                loop=loop,
                # Keep native pixels while draining; convert to RGB only for
                # sampled frames, rather than every published camera frame.
                capacity=1,
            )
        )
        stream = factory(self._track, self._loop)
        self._stream = stream
        last_emit: float | None = None
        pending = None
        finished = False
        timestamp_origin = None
        ready = asyncio.Event()
        self._metrics.setdefault("replaced_encode_waiting", 0)

        async def encode_latest():
            nonlocal pending
            while True:
                await ready.wait()
                ready.clear()
                item, pending = pending, None
                if item is None:
                    if finished:
                        return
                    continue
                event, received_at = item
                packet = await asyncio.to_thread(_frame_event_to_jpeg_packet, event, captured_at=received_at)
                if packet is not None and not self._stop.is_set():
                    self._metrics["emitted"] += 1
                    self._metrics["last_encode_seconds"] = (utc_now()-received_at).total_seconds()
                    try:
                        delivered = sink(packet)
                        if inspect.isawaitable(delivered):
                            await delivered
                    except Exception as exc:  # failed admission drops this frame only
                        self._metrics["delivery_errors"] += 1
                        logger.warning("rtc video track: frame delivery failed (%s)", type(exc).__name__)
                elif packet is None:
                    self._metrics["unreadable"] += 1
                if finished and pending is None:
                    return

        encoder = asyncio.create_task(encode_latest())
        try:
            async for event in stream:
                if self._stop.is_set():
                    break
                # A ready SDK backlog must not monopolize the asyncio loop.
                await asyncio.sleep(0)
                now = self._clock()
                self._metrics["received"] += 1
                if self._metrics["received"] == 1:
                    logger.info("session_start stage=rtc_first_frame elapsed_ms=%.2f",
                                (time.monotonic() - first_frame_started) * 1000)
                self._last_received = now
                self._metrics["last_sdk_timestamp_us"] = getattr(event, "timestamp_us", None)
                self._metrics["receive_width"] = getattr(getattr(event, "frame", None), "width", None)
                self._metrics["receive_height"] = getattr(getattr(event, "frame", None), "height", None)
                self._metrics["receive_rotation"] = getattr(event, "rotation", 0)
                sdk_time = getattr(event, "timestamp_us", None)
                if isinstance(sdk_time, (int, float)):
                    if timestamp_origin is None:
                        timestamp_origin = (sdk_time, now)
                    self._metrics["relative_delivery_lag_seconds"] = max(
                        0.0, now-timestamp_origin[1]-(sdk_time-timestamp_origin[0])/1_000_000)
                if self._metrics["received"] % 120 == 1:
                    logger.info("rtc receive pixels=%sx%s rotation=%s sdk_timestamp_us=%s relative_lag_s=%s",
                                self._metrics["receive_width"], self._metrics["receive_height"],
                                self._metrics["receive_rotation"], sdk_time,
                                self._metrics.get("relative_delivery_lag_seconds"))
                if last_emit is not None and now - last_emit < self._min_emit_interval_s:
                    self._metrics["skipped_cadence"] += 1
                    continue  # drain without converting/encoding (cheap)
                # Drain native delivery independently of JPEG work: one active
                # conversion plus one latest waiting event, never a backlog.
                if pending is not None:
                    self._metrics["replaced_encode_waiting"] += 1
                pending = (event, utc_now())
                last_emit = now
                ready.set()
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001
            self._metrics["pump_errors"] += 1
            logger.warning("rtc video track: frame pump stopped unexpectedly")
        finally:
            finished = True
            ready.set()
            await encoder
            try:
                await stream.aclose()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None


def _frame_event_to_jpeg_packet(
    event: Any, *, captured_at: datetime | None = None,
) -> VideoFramePacket | None:
    from livekit import rtc

    try:
        captured_at = captured_at or utc_now()
        frame = event.frame
        if frame.type != rtc.VideoBufferType.RGB24:
            rgb = frame.convert(rtc.VideoBufferType.RGB24)
        else:
            rgb = frame
        width, height = rgb.width, rgb.height
        if width <= 0 or height <= 0:
            return None
        image = Image.frombytes("RGB", (width, height), bytes(rgb.data))
        # WebRTC pixels are not necessarily in display orientation. Apply the
        # clockwise metadata rotation before detection/OCR and normalization.
        turns = int(getattr(event, "rotation", 0))
        if turns in (1, 2, 3):
            image = image.rotate(-90 * turns, expand=True)
        buf = io.BytesIO()
        image.save(buf, format="JPEG", quality=85)
        payload = buf.getvalue()
        if len(payload) < 16:
            return None
        return VideoFramePacket(
            image_bytes=payload,
            content_type="image/jpeg",
            captured_at=captured_at,
        )
    except Exception:  # noqa: BLE001
        logger.debug("rtc video track: skipped unreadable frame")
        return None
