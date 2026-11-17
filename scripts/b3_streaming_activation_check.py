#!/usr/bin/env python3
"""B3 activation check — no tokens or secrets printed."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/api/v1"
CONSENT = {
    "policy_version": "b3-activation",
    "camera": True,
    "microphone": False,
    "live_stream": True,
}


def post(path: str, body: dict, headers: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8")
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(f"{BASE}/{path}", data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def main() -> int:
    ok = True
    with urllib.request.urlopen(f"{BASE}/health", timeout=8) as r:
        health = json.loads(r.read().decode("utf-8"))
        print("health", r.status, health.get("status"), health.get("service"))
        ok = ok and r.status == 200

    with urllib.request.urlopen(f"{BASE}/capabilities", timeout=8) as r:
        cap = json.loads(r.read().decode("utf-8"))
        print(
            "capabilities",
            {
                "media_streaming_enabled": cap.get("media_streaming_enabled"),
                "frame_ingestion_enabled": cap.get("frame_ingestion_enabled"),
                "livekit": cap.get("livekit"),
            },
        )
        ok = ok and cap.get("media_streaming_enabled") is True
        ok = ok and (cap.get("livekit") or {}).get("configured") is True

    sc, sess = post("sessions", {"consent": CONSENT})
    sid = sess["session"]["session_id"]
    bearer = sess["credential"]["access_token"]
    print("session", sc, "room_name", sess["session"].get("room_name"))

    try:
        tc, body = post(
            "livekit/token",
            {"session_id": sid, "role": "publisher"},
            headers={"Authorization": f"Bearer {bearer}"},
        )
        jwt = body.get("token", "")
        print(
            "publisher_token",
            tc,
            {
                "jwt_parts": jwt.count(".") + 1 if jwt else 0,
                "room_name": body.get("room_name"),
                "livekit_url_set": bool(body.get("livekit_url")),
                "expires_at_set": bool(body.get("expires_at")),
            },
        )
        ok = ok and tc == 200 and jwt.count(".") == 2
        ok = ok and body.get("room_name") == f"assist-{sid}"

        # Verify JWT locally (no print of claims beyond identity pattern)
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
        from app.config import get_settings
        from livekit.api import TokenVerifier

        settings = get_settings()
        claims = TokenVerifier(settings.livekit_api_key, settings.livekit_api_secret).verify(jwt)
        print(
            "jwt_verified",
            {
                "identity_prefix": claims.identity[:7] if claims.identity else None,
                "room": claims.video.room if claims.video else None,
                "can_publish": claims.video.can_publish if claims.video else None,
            },
        )
        ok = ok and claims.identity == f"mobile-{sid}"
    except urllib.error.HTTPError as exc:
        err = json.loads(exc.read().decode("utf-8"))
        print("publisher_token_FAIL", exc.code, err.get("error"))
        ok = False

    print("b3_activation_ok", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())