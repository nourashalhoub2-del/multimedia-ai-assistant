"""Explicit local-server opt-in. Synthetic identities/black frames; no private media."""
import asyncio
import base64
import json
import os
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest

pytestmark = pytest.mark.skipif(os.getenv("VIEWSENSE_PRIVACY_REAL_TEST")!="1",reason="local LiveKit opt-in only")


@pytest.mark.asyncio
async def test_viewer_grant_cannot_be_rebound_to_original_room():
    from dotenv import dotenv_values
    from livekit import api,rtc
    from app.config import Settings
    from app.core.datetime_utils import utc_now
    from app.schemas.sessions import ConsentRecord
    from app.schemas.livekit import LiveKitTokenCreate
    from app.services.sessions.registry import Principal
    from app.services.livekit.token import create_session_livekit_token
    from app.services.livekit.privacy_rooms import rooms,POLICY
    local=dotenv_values(Path(__file__).resolve().parents[3]/"livekit"/".env")
    settings=Settings(_env_file=None,MEDIA_STREAMING_ENABLED=True,BACKEND_LIVE_ANONYMIZATION_ENABLED=True,
        LIVEKIT_API_KEY=local["LIVEKIT_API_KEY"],LIVEKIT_API_SECRET=local["LIVEKIT_API_SECRET"],LIVEKIT_URL="ws://127.0.0.1:7880")
    sid=uuid4();canonical=f"assist-{sid}";raw_name,view_name=rooms(canonical);now=utc_now()
    consent=ConsentRecord(policy_version=POLICY,camera=True,live_stream=True,recorded_at=now)
    def token(role):
        principal=Principal(session_id=sid,role="owner" if role=="publisher" else "viewer",
            credential_id=uuid4(),expires_at=now+timedelta(minutes=2))
        return create_session_livekit_token(LiveKitTokenCreate(session_id=sid,role=role),principal,consent,settings,now,canonical).token
    client=api.LiveKitAPI(settings.livekit_url,settings.livekit_api_key,settings.livekit_api_secret)
    publisher,viewer,attacker=rtc.Room(),rtc.Room(),rtc.Room()
    try:
        for name in (raw_name,view_name):await client.room.create_room(api.CreateRoomRequest(name=name,max_participants=4))
        await asyncio.wait_for(publisher.connect(settings.livekit_url,token("publisher")),10)
        valid=token("viewer")
        await asyncio.wait_for(viewer.connect(settings.livekit_url,valid),10)
        assert publisher.name==raw_name and viewer.name==view_name
        source=rtc.VideoSource(64,64)
        track=rtc.LocalVideoTrack.create_video_track("synthetic-original",source)
        await publisher.local_participant.publish_track(track,rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_CAMERA))
        source.capture_frame(rtc.VideoFrame(64,64,rtc.VideoBufferType.RGB24,bytes(64*64*3)))
        assert not viewer.remote_participants
        head,payload,signature=valid.split(".")
        body=json.loads(base64.urlsafe_b64decode(payload+"="*(-len(payload)%4)))
        body["video"]["room"]=raw_name
        forged=".".join((head,base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("="),signature))
        with pytest.raises(rtc.ConnectError):
            await asyncio.wait_for(attacker.connect(settings.livekit_url,forged),10)
    finally:
        await asyncio.gather(publisher.disconnect(),viewer.disconnect(),attacker.disconnect(),return_exceptions=True)
        for name in (raw_name,view_name):
            try:await client.room.delete_room(api.DeleteRoomRequest(room=name))
            except Exception:pass
        await client.aclose()
