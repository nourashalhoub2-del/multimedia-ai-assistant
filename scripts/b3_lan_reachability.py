#!/usr/bin/env python3
"""B3: LAN reachability for backend :8000 and LiveKit :7880 (no secrets printed)."""

from __future__ import annotations

import json
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
BACKEND = "http://192.168.1.119:8000/api/v1"
LIVEKIT_WS = "ws://192.168.1.119:7880"


def _get(url: str) -> tuple[int, dict | None]:
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        return exc.code, None
    except OSError as exc:
        print(f"FAIL {url} -> {type(exc).__name__}")
        return 0, None


def main() -> int:
    ok = True
    code, health = _get(f"{BACKEND}/health")
    print("backend_health", code, health.get("status") if health else None)
    ok = ok and code == 200

    code, cap = _get(f"{BACKEND}/capabilities")
    if cap:
        print(
            "capabilities",
            {
                "media_streaming_enabled": cap.get("media_streaming_enabled"),
                "livekit_configured": (cap.get("livekit") or {}).get("configured"),
            },
        )
    ok = ok and code == 200

    proc = subprocess.run(
        [sys.executable, str(_REPO / "scripts" / "livekit_preflight.py"), LIVEKIT_WS, "--phone-test"],
        cwd=str(_REPO),
        timeout=30,
    )
    print("livekit_preflight_exit", proc.returncode)
    ok = ok and proc.returncode == 0
    print("b3_lan_reachability_ok", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())