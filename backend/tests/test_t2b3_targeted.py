import io
import threading
from types import SimpleNamespace

import pytest
from PIL import Image

from app.services.livekit.rtc_video_track import _frame_event_to_jpeg_packet
from app.services.vision.onnx_yolo import letterbox, unletterbox
from app.services.vision.preprocessing import DecodedImage
from app.services.vision.pipeline import VisionResult
from app.services.vlm.frame_image_cache import EphemeralVlmFrameCache
from tests.test_livekit_frame_sampler import _live, detector, sampler_stack  # noqa: F401


def test_rtc_rotation_and_portrait_letterbox_roundtrip():
    from livekit import rtc
    import numpy as np
    image = Image.new('RGB', (96, 72), 'red')
    image.paste('blue', (0, 36, 96, 72))
    event = SimpleNamespace(rotation=1, frame=SimpleNamespace(
        type=rtc.VideoBufferType.RGB24, width=96, height=72, data=image.tobytes()))
    packet = _frame_event_to_jpeg_packet(event)
    rotated = Image.open(io.BytesIO(packet.image_bytes))
    assert rotated.size == (72, 96)
    assert rotated.getpixel((5, 48))[2] > 200  # clockwise: bottom becomes left
    decoded = DecodedImage(72, 96, rotated.convert('RGB').tobytes())
    _, transform = letterbox(decoded, (640, 640))
    original = np.array([[18., 24., 54., 72.]])
    network = original * transform.scale
    network[:, [0, 2]] += transform.pad_x
    network[:, [1, 3]] += transform.pad_y
    assert np.allclose(unletterbox(network, transform), original)


def test_warning_published_at_detection_before_ocr(sampler_stack):
    from tests.test_proximity_alerts import frame
    from app.services.alerts import AlertPolicy, ProactiveAlertService
    sampler, _, _, registry, clock = sampler_stack
    sid, _, _ = _live(registry)
    ingestion = sampler._ingestion
    ingestion._vlm_frame_cache = EphemeralVlmFrameCache()
    ingestion._alerts = ProactiveAlertService(AlertPolicy(proximity_only=True), clock=clock)
    evidence = frame(clock, sid, large=True)
    result = VisionResult('partial', evidence, preview_rgb=(bytes(3*8*8), 8, 8))
    ingestion._publish_current(sid, result)
    events, _ = ingestion._alerts.list_alerts(sid)
    assert len(events) == 1 and events[0].captured_at == evidence.captured_at
    ingestion._publish_current(sid, result)
    assert len(ingestion._alerts.list_alerts(sid)[0]) == 1


@pytest.mark.parametrize('question', ["What's happening in this scene?", 'Explain this image',
                                    'What is visible?', 'What is in this picture?'])
def test_scene_understanding_is_not_unknown(question):
    from app.services.grounding.intent import classify
    assert classify(question) == 'scene'


def test_inference_queue_restores_t2b2_fifo():
    from app.services.inference_gate import InferenceGate
    gate = InferenceGate()
    order = []
    def run(stage):
        with gate.hold(stage):
            order.append(stage)
    with gate.hold('active'):
        background = threading.Thread(target=run, args=('embedding',))
        background.start()
        # Wait for actual enqueue, not a wall-clock race.
        import time
        end = time.monotonic() + 2
        while len(gate._waiting) < 1 and time.monotonic() < end:
            time.sleep(.001)
        requested = threading.Thread(target=run, args=('ocr_read',))
        requested.start()
        while len(gate._waiting) < 2 and time.monotonic() < end:
            time.sleep(.001)
        assert len(gate._waiting) == 2
    background.join(2); requested.join(2)
    assert order == ['embedding', 'ocr_read']
