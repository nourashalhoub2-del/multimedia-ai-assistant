"""Read-only identification of this trial; no credentials, images or transcripts."""
import asyncio
import json
import re
from datetime import datetime,timezone
from pathlib import Path

import psycopg
from livekit import api
from app.config import Settings

ROOT=Path(__file__).resolve().parents[1]


async def inspect():
    settings=Settings()
    trial_log=(ROOT/'tmp/phase7d4c1-isolated.err.log').read_text(errors='replace')
    logged_ids=sorted(set(re.findall(r'Disconnected from room "assist-([0-9a-f-]{36})-(?:raw|view)"',trial_log)))
    start=datetime.fromtimestamp((ROOT/'tmp/phase7d4c1-isolated.err.log').stat().st_ctime,timezone.utc)
    stop=datetime.fromtimestamp((ROOT/'docs/results/phase7d4c1-stop-snapshot.json').stat().st_mtime,timezone.utc)
    with psycopg.connect(settings.database_url,connect_timeout=3,options='-c default_transaction_read_only=on') as db:
        rows=db.execute('''SELECT s.session_id,s.created_at,s.ended_at,s.room_generation,c.policy_version
            FROM assistant_sessions s JOIN LATERAL
            (SELECT policy_version FROM session_consent_records WHERE session_id=s.session_id
             ORDER BY recorded_at DESC LIMIT 1) c ON true
            WHERE EXISTS (SELECT 1 FROM session_consent_records trial
                WHERE trial.session_id=s.session_id AND trial.recorded_at >= %s
                AND trial.recorded_at <= %s AND trial.policy_version=%s)
            ORDER BY s.created_at DESC LIMIT 5''',(start,stop,'backend-live-anonymization-v1')).fetchall()
    client=api.LiveKitAPI(settings.livekit_url,settings.livekit_api_key,settings.livekit_api_secret)
    try:existing=(await client.room.list_rooms(api.ListRoomsRequest())).rooms
    finally:await client.aclose()
    candidates=[]
    for sid,created,ended,generation,policy in rows:
        pattern=re.compile(r'assist-'+re.escape(str(sid))+r'(?:-g[1-9][0-9]*)?-(raw|view)')
        candidates.append(dict(sessionId=str(sid),createdAt=created.isoformat(),endedAt=ended.isoformat() if ended else None,
            roomGeneration=generation,policyVersion=policy,
            associatedRooms=[r.name for r in existing if pattern.fullmatch(r.name)]))
    result=dict(readOnly=True,registryBackend=settings.session_registry_backend,
        windowStart=start.isoformat(),windowEnd=stop.isoformat(),candidates=candidates,
        loggedTrials=[dict(sessionId=sid,evidence='isolated relay disconnect log',
            associatedRooms=[r.name for r in existing if r.name in (f'assist-{sid}-raw',f'assist-{sid}-view')])
            for sid in logged_ids])
    if len(candidates)==1 or len(logged_ids)==1:
        (ROOT/'docs/results/phase7d4c1-session-scope.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))


if __name__=='__main__':asyncio.run(inspect())
