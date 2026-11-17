#!/usr/bin/env python3
"""B2: Copy LiveKit creds from livekit/.env into repo-root .env (never prints secrets)."""

from __future__ import annotations

from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
LK_ENV = _REPO / "livekit" / ".env"
ROOT_ENV = _REPO / ".env"


def _parse_env(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip()
    return out


def main() -> int:
    if not LK_ENV.is_file():
        print(f"MISSING {LK_ENV}")
        return 1
    lk = _parse_env(LK_ENV)
    for required in ("LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
        if not lk.get(required, "").strip():
            print(f"MISSING {required} in livekit/.env")
            return 1
    lines = [
        "# ViewSense local development (gitignored). B2: aligned with livekit/.env",
        "APP_ENV=development",
        "SESSION_AUTH_MODE=enforced",
        "MEDIA_STREAMING_ENABLED=false",
        "FRAME_INGESTION_ENABLED=false",
        "LIVEKIT_FRAME_SAMPLER_ENABLED=false",
        f"LIVEKIT_API_KEY={lk['LIVEKIT_API_KEY']}",
        f"LIVEKIT_API_SECRET={lk['LIVEKIT_API_SECRET']}",
        "LIVEKIT_URL=ws://192.168.1.119:7880",
        "LIVEKIT_ROOM_CONTROL=none",
    ]
    ROOT_ENV.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"OK wrote {ROOT_ENV} ({len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())