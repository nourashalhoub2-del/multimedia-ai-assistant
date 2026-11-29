"""One-session local feasibility relay; no original media in the viewer room."""
import asyncio
import logging
import threading
import time
from collections import Counter

from app.core.exceptions import ServiceUnavailableError
from app.services.livekit.privacy_frames import FrameWorker
from app.services.livekit.privacy_rooms import require_consent, rooms, worker_token
from app.services.livekit.rtc_video_track import RtcVideoTrackSource

log = logging.getLogger(__name__)


def rgb_frame(event):
    import numpy as np
    from livekit import rtc
    frame = event.frame.convert(rtc.VideoBufferType.RGB24)
    pixels = np.frombuffer(frame.data,np.uint8).reshape(frame.height,frame.width,3)
    rotation = int(getattr(event,"rotation",0))
    if rotation in (90,180,270):
        rotation //= 90
    if rotation not in (0,1,2,3):
        raise ValueError("Invalid rotation")
    pixels = np.ascontiguousarray(np.rot90(pixels,-rotation))
    return pixels.tobytes(),pixels.shape[1],pixels.shape[0]


class BackendPrivacyCoordinator:
    def __init__(self, *, settings, registry, consumer, loop, **unused):
        self.settings,self.registry,self.consumer,self.loop = settings,registry,consumer,loop
        self._lock = threading.Lock()
        self._switch_lock = asyncio.Lock()
        self.target = None
        self.task = None
        self.stopped = True
        self.counts = Counter()
        self.elapsed_ms = 0.
        self.question_ms = 0.
        self.started = None

    async def start(self):
        self.stopped = False

    def _valid(self, target):
        try:
            from app.services.livekit.session_binding import resolve_session_room
            parsed = resolve_session_room(self.registry,target[0])
            require_consent(self.registry.media_snapshot(parsed.session_id).consent)
            return not self.stopped and self.target == target
        except Exception:
            return False

    def schedule_publisher(self, *, room_name, publisher_identity):
        target = (room_name,publisher_identity)
        with self._lock:
            if self.stopped:
                raise ServiceUnavailableError("Privacy relay unavailable.")
            if self.target and self.target != target and self._valid(self.target):
                raise ServiceUnavailableError("Single-session privacy prototype is busy.")
            if self.target == target:
                return
            self.target = target
        self.loop.call_soon_threadsafe(lambda: asyncio.create_task(self._switch(target)))

    async def _switch(self, target):
        async with self._switch_lock:
            old,self.task = self.task,None
            if old:
                old.cancel()
                await asyncio.gather(old,return_exceptions=True)
            if self._valid(target):
                self.counts.clear()
                self.elapsed_ms = 0.
                self.question_ms = 0.
                self.started = None
                self.task = asyncio.create_task(self._serve(target))

    def unschedule_room(self, room_name):
        if self.target and self.target[0] == room_name:
            self.target = None
            self.loop.call_soon_threadsafe(lambda: self.task.cancel() if self.task else None)

    async def stop(self):
        self.stopped = True
        self.target = None
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task,return_exceptions=True)
            self.task = None

    def metrics(self):
        frames = self.counts["protected"]+self.counts["opaque"]
        elapsed = max(.001,time.monotonic()-self.started) if self.started else 1.
        return {**self.counts,"meanProcessingMs":self.elapsed_ms/max(1,self.counts["processed"]),
                "protectedFps":self.counts["protected"]/elapsed,"outputFps":frames/elapsed,
                "meanQuestionMs":self.question_ms/max(1,self.counts["questions"])}

    def record_question(self, elapsed_ms, status):
        if self.target and self.started and self._valid(self.target):
            self.question_ms += elapsed_ms
            self.counts["questions"] += 1
            self.counts["question_failures"] += int(status >= 400)

    async def _serve(self, target):
        from livekit import rtc
        canonical,publisher = target
        raw,view = rtc.Room(),rtc.Room()
        tasks = set()
        analysis = None
        stream = None
        latest = None
        available = asyncio.Event()
        output = None
        opaque = None
        last_success = 0.
        worker = None
        worker_ready = False
        previous_timestamp = 0
        data_queue = asyncio.Queue(maxsize=8)
        failed = asyncio.Event()

        def spawn(coroutine):
            task = asyncio.create_task(coroutine)
            tasks.add(task)
            def done(completed):
                tasks.discard(completed)
                if not completed.cancelled() and completed.exception() is not None:
                    failed.set()
            task.add_done_callback(done)
            return task

        async def messages():
            while self._valid(target):
                destination,data,topic = await data_queue.get()
                if self._valid(target):
                    await destination.local_participant.publish_data(data,reliable=True,topic=topic)

        def route(packet, destination, prefix):
            participant = getattr(packet,"participant",None)
            if (self._valid(target) and participant and participant.identity.startswith(prefix)
                    and 0 < len(packet.data) <= 4096 and not data_queue.full()):
                data_queue.put_nowait((destination,bytes(packet.data),getattr(packet,"topic", "")))

        raw.on("data_received",lambda packet:route(packet,view,publisher))
        from app.services.livekit.session_binding import parse_assist_room
        session_id = parse_assist_room(canonical).session_id
        view.on("data_received",lambda packet:route(packet,raw,f"dashboard-{session_id}-"))

        async def audio(track):
            source = rtc.AudioSource(48000,1,queue_size_ms=100)
            local = rtc.LocalAudioTrack.create_audio_track("consented-audio",source)
            await view.local_participant.publish_track(local,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            audio_stream = rtc.AudioStream(track,sample_rate=48000,num_channels=1,capacity=1)
            try:
                async for event in audio_stream:
                    if not self._valid(target) or not self.registry.media_snapshot(session_id).consent.microphone:
                        break
                    await source.capture_frame(event.frame)
            finally:
                await audio_stream.aclose()
                await source.aclose()

        async def read_video(track):
            nonlocal stream,latest,analysis,previous_timestamp
            # Existing original-frame sampler/AI/storage path remains intact.
            analysis = RtcVideoTrackSource(track=track,loop=self.loop)
            self.consumer.attach(room_name=canonical,participant_identity=publisher,source=analysis)
            stream = rtc.VideoStream.from_track(track=track,capacity=1)
            async for event in stream:
                if not self._valid(target):
                    break
                timestamp = getattr(event,"timestamp_us",0)
                if self.started is None:
                    self.started = time.monotonic()
                if timestamp <= previous_timestamp:
                    self.counts["timestamp_rejected"] += 1
                    continue
                previous_timestamp = timestamp
                if latest is not None:
                    self.counts["replaced_latest"] += 1
                latest = event,time.monotonic()
                available.set()
                await asyncio.sleep(0)

        video_started = False
        raw.on("track_unpublished",lambda publication,participant:failed.set()
               if participant.identity == publisher else None)
        raw.on("participant_disconnected",lambda participant:failed.set()
               if participant.identity == publisher else None)
        @raw.on("track_subscribed")
        def subscribed(track, publication, participant):
            nonlocal video_started
            if not self._valid(target) or participant.identity != publisher:
                return
            if track.kind == rtc.TrackKind.KIND_VIDEO and not video_started:
                video_started = True
                spawn(read_video(track))
            elif track.kind == rtc.TrackKind.KIND_AUDIO and self.registry.media_snapshot(session_id).consent.microphone:
                spawn(audio(track))

        async def shield():
            nonlocal last_success
            while self._valid(target):
                if output and opaque and time.monotonic()-last_success > .18:
                    output.capture_frame(opaque)
                    self.counts["opaque"] += 1
                await asyncio.sleep(1/12)

        async def process_video():
            nonlocal latest,output,opaque,last_success,worker,worker_ready
            dimensions = None
            while self._valid(target):
                await available.wait()
                available.clear()
                item,latest = latest,None
                if item is None:
                    continue
                event,born = item
                try:
                    rgb,w,h = await asyncio.to_thread(rgb_frame,event)
                    if dimensions != (w,h):
                        dimensions = w,h
                        opaque = rtc.VideoFrame(w,h,rtc.VideoBufferType.RGB24,bytes(w*h*3))
                    if output is None:
                        output = rtc.VideoSource(w,h)
                        local = rtc.LocalVideoTrack.create_video_track("viewsense-anonymized",output)
                        options = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_CAMERA,simulcast=False,
                            video_encoding=rtc.VideoEncoding(max_bitrate=1_500_000,max_framerate=12))
                        await view.local_participant.publish_track(local,options)
                    if worker is None:
                        worker = FrameWorker()
                        worker_ready = False
                    if not worker_ready:
                        worker_ready = worker.ready()
                        self.counts["initializing"] += 1
                        continue
                    budget = .18-(time.monotonic()-born)
                    if budget <= 0:
                        self.counts["stale"] += 1
                        continue
                    result = await asyncio.to_thread(worker.run,rgb,w,h,budget)
                    self.counts["processed"] += 1
                    self.elapsed_ms += (time.monotonic()-born)*1000
                    if result is None:
                        self.counts["worker_rejected"] += 1
                        await asyncio.to_thread(worker.close)
                        worker = None
                        continue
                    pixels,faces,latency = result
                    self.counts["faces_detected"] += faces
                    self.counts["max_faces"] = max(self.counts["max_faces"],faces)
                    # Conservative feasibility mode: empty detection is opaque.
                    if not faces:
                        self.counts["no_faces"] += 1
                        continue
                    if not self._valid(target) or time.monotonic()-born > .18:
                        self.counts["stale"] += 1
                        continue
                    output.capture_frame(rtc.VideoFrame(w,h,rtc.VideoBufferType.RGB24,pixels))
                    last_success = born
                    self.counts["protected"] += 1
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.counts["processing_error"] += 1
                    last_success = 0.
                    if worker and not worker.process.is_alive():
                        await asyncio.to_thread(worker.close)
                        worker = None

        try:
            raw_name,view_name = rooms(canonical)
            await view.connect(self.settings.livekit_url,worker_token(self.settings,canonical,output=True,
                microphone=self.registry.media_snapshot(session_id).consent.microphone))
            await raw.connect(self.settings.livekit_url,worker_token(self.settings,canonical,output=False))
            spawn(shield());spawn(process_video());spawn(messages())
            while self._valid(target) and not failed.is_set() and raw.connection_state != rtc.ConnectionState.CONN_DISCONNECTED and view.connection_state != rtc.ConnectionState.CONN_DISCONNECTED:
                await asyncio.sleep(.1)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.counts["relay_error"] += 1
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            if analysis:
                analysis.stop()
                self.consumer.detach()
            if stream:
                await stream.aclose()
            if worker:
                await asyncio.to_thread(worker.close)
            await raw.disconnect()
            await view.disconnect()
            # An unavailable relay must also stop original transport, including
            # already connected participants whose JWT has not expired.
            from app.api.deps import get_room_controller
            from app.services.livekit.room_control import close_room_safely
            try:
                await asyncio.to_thread(close_room_safely,get_room_controller(),canonical,reason="session_ended")
            except RuntimeError:
                pass
            if self.target == target:
                self.target = None
            log.info("privacy relay stopped: counts=%s",self.metrics())
