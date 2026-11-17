#!/usr/bin/env python3
"""B2 HTTP checks (no secrets printed)."""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000/api/v1"


def get(path: str) -> tuple[int, dict | str]:
    req = urllib.request.Request(f"{BASE}/{path}", method="GET")
    with urllib.request.urlopen(req, timeout=10) as resp:
        raw = resp.read().decode("utf-8")
        try:
            return resp.status, json.loads(raw)
        except json.JSONDecodeError:
            return resp.status, raw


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
    try:
        code, health = get("health")
        print("health", code, health if isinstance(health, dict) else health[:80])
    except Exception as exc:
        print("health ERR", exc)
        return 1

    code, cap = get("capabilities")
    print(
        "capabilities",
        code,
        {
            "media_streaming_enabled": cap.get("media_streaming_enabled"),
            "frame_ingestion_enabled": cap.get("frame_ingestion_enabled"),
            "livekit": cap.get("livekit"),
        },
    )
    if cap.get("media_streaming_enabled") is not False:
        ok = False
    lk = cap.get("livekit") or {}
    if not lk.get("configured"):
        ok = False

    consent = {
        "policy_version": "b2-local",
        "camera": True,
        "microphone": False,
        "live_stream": True,
    }
    try:
        sc, sess = post("sessions", {"consent": consent})
        sid = sess["session"]["session_id"]
        token = sess["credential"]["access_token"]
        print("session", sc, "session_id_len", len(sid))
    except Exception as exc:
        print("session ERR", exc)
        return 1

    try:
        tc, body = post(
            "livekit/token",
            {"session_id": sid, "role": "publisher"},
            headers={"Authorization": f"Bearer {token}"},
        )
        print("livekit_token UNEXPECTED", tc, body)
        ok = False
    except urllib.error.HTTPError as exc:
        err = json.loads(exc.read().decode("utf-8"))
        print("livekit_token", exc.code, err.get("error"))
        if exc.code != 503 or err.get("error") != "streaming_disabled":
            ok = False

    print("b2_http_ok", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())