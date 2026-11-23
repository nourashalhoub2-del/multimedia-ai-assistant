"""Opt-in local YOLO/API check on generated scene and a crop, not measured distance."""
import io
import os
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.config import get_settings
from app.main import create_app
from tests.test_frame_ingestion_api import start, send

pytestmark=[pytest.mark.integration,pytest.mark.skipif(not os.environ.get('VIEWSENSE_REAL_YOLO_ONNX'),
                                                     reason='Existing local ONNX model required')]


def test_real_normal_large_duplicate_stale_and_authenticated_alerts(monkeypatch):
    settings = {'APP_ENV':'test','SESSION_AUTH_MODE':'enforced','PROACTIVE_ALERTS_ENABLED':'true',
        'ALERT_PROXIMITY_ONLY':'true','FRAME_INGESTION_ENABLED':'true','FRAME_INGEST_WORKER_ENABLED':'false',
        'ALERT_OBSTACLE_CLASSES':'chair,laptop',
        'SESSION_REGISTRY_BACKEND':'memory','SESSION_STORE_BACKEND':'memory','VISUAL_MEMORY_BACKEND':'memory',
        'MEDIA_STREAMING_ENABLED':'false','LIVEKIT_ROOM_CONTROL':'none','LIVEKIT_FRAME_SAMPLER_ENABLED':'false',
        'VISION_DETECTOR':'yolo_onnx','VISION_DETECTOR_MODEL_PATH':os.environ['VIEWSENSE_REAL_YOLO_ONNX'],
        'VISION_THREADS':'1','VISION_OCR':'none','EMBEDDING_PROVIDER':'none','VLM_PROVIDER':'grounded'}
    for key,value in settings.items(): monkeypatch.setenv(key,value)
    get_settings.cache_clear()
    original=(Path(__file__).resolve().parents[2]/'benchmarks/fixtures/real/office_clean.jpg').read_bytes()
    crop=Image.open(io.BytesIO(original)).crop((120,220,355,512))
    buffer=io.BytesIO()
    crop.save(buffer,'JPEG')
    uncertain_crop=buffer.getvalue()
    large=(Path(__file__).resolve().parents[2]/'benchmarks/fixtures/real/laptop_clean.jpg').read_bytes()
    try:
        with TestClient(create_app()) as client:
            sid,token=start(client)
            path=f'/api/v1/sessions/{sid}/alerts'
            headers={'Authorization':f'Bearer {token}'}
            def post(image,age=0):
                return send(client,sid,token,data=image,ctype='image/jpeg',
                            captured=(datetime.now(timezone.utc)-timedelta(seconds=age)).isoformat())
            normal=post(original)
            assert normal.status_code==200,normal.text
            assert client.get(path,headers=headers).json()['alerts']==[]
            time.sleep(1.05)
            close=post(large)
            assert close.status_code==200,close.text
            events=client.get(path,headers=headers).json()['alerts']
            assert len(events)==1, (close.json(),events)
            assert events[0]['alert_type']=='proximity' and events[0]['value']=='laptop'
            assert 'Distance unknown' in events[0]['message']
            duplicate=post(large)
            assert duplicate.status_code==200 and duplicate.json()['status']=='duplicate'
            assert client.get(path,params={'after_seq':1},headers=headers).json()['alerts']==[]
            assert client.get(path).status_code==401
            other,other_token=start(client)
            assert client.get(path,headers={'Authorization':f'Bearer {other_token}'}).status_code==403
            assert client.put(path+'/preferences',headers=headers,json={'enabled':False}).status_code==200
            assert client.post(f'/api/v1/sessions/{sid}/end',headers=headers).status_code==200
            assert client.get(path,headers=headers).status_code==401
            # A fresh session receiving an old image must not warn.
            sid,token=start(client)
            stale=post(large,age=6)
            assert stale.status_code==200,stale.text
            assert client.get(f'/api/v1/sessions/{sid}/alerts',headers={'Authorization':f'Bearer {token}'}).json()['alerts']==[]
            print('Real YOLO: normal chair silent; large laptop warns; duplicate/stale silent; 401/403/end verified.')
    finally:
        get_settings.cache_clear()
