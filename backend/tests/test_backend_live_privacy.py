from datetime import timedelta
from uuid import uuid4
import base64
import json
import threading

import numpy as np
import pytest

from app.config import Settings
from app.core.datetime_utils import utc_now
from app.core.exceptions import ForbiddenError, ServiceUnavailableError
from app.schemas.sessions import ConsentRecord
from app.schemas.livekit import LiveKitTokenCreate
from app.services.livekit.privacy_frames import FaceFrameProcessor, FrameWorker
from app.services.livekit.privacy_rooms import POLICY, rooms, canonical_room, worker_token, PrivacyRoomController
from app.services.livekit.token import create_session_livekit_token
from app.services.sessions.registry import Principal, media_consent_withdrawn


def config(**kwargs):
    return Settings(_env_file=None, MEDIA_STREAMING_ENABLED=True,
                    LIVEKIT_API_KEY="synthetic", LIVEKIT_API_SECRET="synthetic-test-secret-32-bytes-long",
                    LIVEKIT_URL="ws://localhost:7880", BACKEND_LIVE_ANONYMIZATION_ENABLED=True, **kwargs)


def consent(policy=POLICY):
    return ConsentRecord(policy_version=policy,camera=True,live_stream=True,recorded_at=utc_now())


def claims(token):
    part=token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(part+"="*(-len(part)%4)))


@pytest.mark.parametrize("role,principal_role,index",[("publisher","owner",0),("viewer","viewer",1),("operator","viewer",1)])
def test_rooms_are_signed_and_role_specific(role,principal_role,index):
    sid=uuid4(); canonical=f"assist-{sid}-g2"; now=utc_now()
    p=Principal(session_id=sid,role=principal_role,credential_id=uuid4(),expires_at=now+timedelta(minutes=5))
    result=create_session_livekit_token(LiveKitTokenCreate(session_id=sid,role=role),p,consent(),config(),now,canonical)
    grant=claims(result.token)["video"]
    assert result.room_name==rooms(canonical)[index]==grant["room"]
    assert grant["canPublish"] is (role=="publisher")
    if role!="publisher":
        with pytest.raises(ForbiddenError):
            create_session_livekit_token(LiveKitTokenCreate(session_id=sid,role=role,room_name=rooms(canonical)[0]),p,consent(),config(),now,canonical)


def test_old_consent_and_cross_session_room_are_denied():
    sid=uuid4();now=utc_now()
    p=Principal(session_id=sid,role="owner",credential_id=uuid4(),expires_at=now+timedelta(minutes=5))
    for record,room in [(consent("2026-11-draft"),f"assist-{sid}"),(consent(),f"assist-{uuid4()}")]:
        with pytest.raises(ForbiddenError):
            create_session_livekit_token(LiveKitTokenCreate(session_id=sid,role="publisher"),p,record,config(),now,room)
    assert media_consent_withdrawn(consent(),consent("2026-11-draft"))
    assert Settings(_env_file=None).backend_live_anonymization_enabled is False


def test_worker_output_and_original_grants_are_disjoint():
    canonical=f"assist-{uuid4()}"
    raw=claims(worker_token(config(),canonical,output=False))["video"]
    view=claims(worker_token(config(),canonical,output=True))["video"]
    assert raw["room"]!=view["room"]
    assert raw["canPublish"] is False and view["canPublish"] is True
    assert canonical_room(raw["room"])==canonical


class Faces:
    def __init__(self,boxes):self.boxes=boxes
    def _faces(self,gray):return self.boxes


def test_multiple_padded_rectangles_original_is_unchanged():
    image=np.random.default_rng(7).integers(0,256,(100,160,3),np.uint8)
    original=image.tobytes()
    output,count,_=FaceFrameProcessor(Faces([(20,20,20,20),(100,50,20,20)])).process(original,160,100)
    assert count==2 and image.tobytes()==original
    pixels=np.frombuffer(output,np.uint8).reshape(image.shape)
    assert not np.array_equal(pixels[12:48,12:48],image[12:48,12:48])
    assert not np.array_equal(pixels[42:78,92:128],image[42:78,92:128])
    assert pixels[12:48,12:48].std(axis=(0,1)).max()<2
    np.testing.assert_array_equal(pixels[0:5],image[0:5])


def test_invalid_geometry_and_empty_faces_never_return_raw_output():
    original=bytes(100*100*3)
    with pytest.raises(ValueError):
        FaceFrameProcessor(Faces([(-1,0,10,10)])).process(original,100,100)
    assert FaceFrameProcessor(Faces([])).process(original,100,100)[0] is None


def test_close_both_rooms_even_when_one_delete_fails():
    from app.services.livekit.room_control import RoomControlError
    class FakeClient:
        async def delete_room(self,name):
            seen.append(name)
            if name.endswith("-raw"):raise RoomControlError("timeout",retryable=True)
    seen=[]
    controller=PrivacyRoomController(lambda:FakeClient(),timeout_seconds=.5)
    canonical=f"assist-{uuid4()}"
    with pytest.raises(RoomControlError):controller.close_room(canonical,reason="session_ended")
    assert set(seen)=={canonical,*rooms(canonical)}


def stuck_worker(pipe):
    pipe.send("ready")
    pipe.recv()
    threading.Event().wait()


def test_hung_child_is_terminated_and_new_worker_can_initialize():
    import time
    worker=FrameWorker(target=stuck_worker)
    try:
        end=time.monotonic()+10
        while not worker.ready() and time.monotonic()<end:time.sleep(.02)
        assert worker.process.is_alive()
        start=time.monotonic()
        assert worker.run(bytes(24*24*3),24,24,timeout=.05) is None
        assert time.monotonic()-start<2
        worker.close();worker.close()
        assert not worker.process.is_alive()
        other=FrameWorker()
        try:
            end=time.monotonic()+10
            while not other.ready() and time.monotonic()<end:time.sleep(.02)
            assert other.process.is_alive()
        finally:other.close()
    finally:worker.close()


def test_unsafe_configuration_is_refused():
    from app.main import _check_auth_mode
    with pytest.raises(RuntimeError):_check_auth_mode(config())


def test_disabled_prototype_cannot_fall_back_to_original_single_room():
    sid=uuid4();now=utc_now()
    principal=Principal(session_id=sid,role="viewer",credential_id=uuid4(),expires_at=now+timedelta(minutes=2))
    settings=config();settings.backend_live_anonymization_enabled=False
    with pytest.raises(ServiceUnavailableError):
        create_session_livekit_token(LiveKitTokenCreate(session_id=sid,role="viewer"),principal,consent(),settings,now,f"assist-{sid}")


@pytest.mark.parametrize("rotation",[0,1,2,3])
def test_rotation_keeps_all_original_pixels_for_correct_rectangles(rotation):
    from types import SimpleNamespace
    from app.services.livekit.privacy_relay import rgb_frame
    pixels=np.arange(4*6*3,dtype=np.uint8).reshape(4,6,3)
    frame=SimpleNamespace(data=pixels.tobytes(),width=6,height=4)
    frame.convert=lambda _:frame
    actual,w,h=rgb_frame(SimpleNamespace(frame=frame,rotation=rotation))
    expected=np.rot90(pixels,-rotation)
    assert (w,h)==(expected.shape[1],expected.shape[0])
    assert actual==expected.tobytes()
