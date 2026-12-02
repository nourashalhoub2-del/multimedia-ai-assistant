#!/usr/bin/env python3
"""B2: align repo-root .env (and the dashboard .env.local) with livekit/.env for LAN testing.

Updates only the managed keys below in an existing root ``.env`` and keeps every other
line. Never prints secret values.

    python scripts/sync_backend_livekit_env.py                 # auto-detect IP, streaming off
    python scripts/sync_backend_livekit_env.py --streaming on  # temporary phone test
    python scripts/sync_backend_livekit_env.py --lan-ip 192.168.1.20 --streaming off

Frame ingest and the LiveKit frame sampler are always written as ``false``: they need
separate approval (docs/b3-first-real-video-test.md). ``--streaming on`` also sets
``LIVEKIT_ROOM_CONTROL=livekit`` (rooms are not auto-created by the LAN LiveKit config);
``--streaming off`` leaves ``LIVEKIT_ROOM_CONTROL`` unchanged.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lan_network import resolve_lan_ip  # noqa: E402

_REPO = Path(__file__).resolve().parents[1]
LK_ENV = _REPO / "livekit" / ".env"
LK_CONFIG = _REPO / "livekit" / "config" / "livekit.lan.yaml"
ROOT_ENV = _REPO / ".env"
DASHBOARD_ENV = _REPO / "frontend" / "dashboard" / ".env.local"

SECRET_KEYS = frozenset({"LIVEKIT_API_SECRET"})
DEFAULT_CORS = ["http://localhost:5173", "http://localhost:8081"]
# Written only when the root .env does not exist yet.
NEW_FILE_DEFAULTS = {
    "APP_ENV": "development",
    "SESSION_AUTH_MODE": "enforced",
    "LIVEKIT_ROOM_CONTROL": "none",
}
_KEY_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def parse_env(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        out[key.strip()] = value.strip().strip('"').strip("'")
    return out


def merge_cors(existing: str | None, origin: str) -> str:
    origins = (
        [o.strip() for o in existing.split(",") if o.strip()]
        if existing is not None
        else list(DEFAULT_CORS)
    )
    if origin not in origins:
        origins.append(origin)
    return ",".join(origins)


def managed_values(
    lk: dict[str, str], lan_ip: str, streaming: bool, existing_cors: str | None
) -> dict[str, str]:
    values = {
        "LIVEKIT_API_KEY": lk["LIVEKIT_API_KEY"],
        "LIVEKIT_API_SECRET": lk["LIVEKIT_API_SECRET"],
        "LIVEKIT_URL": f"ws://{lan_ip}:7880",
        "MEDIA_STREAMING_ENABLED": "true" if streaming else "false",
        "FRAME_INGESTION_ENABLED": "false",
        "LIVEKIT_FRAME_SAMPLER_ENABLED": "false",
        "CORS_ORIGINS": merge_cors(existing_cors, f"http://{lan_ip}:5173"),
    }
    if streaming:
        # livekit.lan.yaml has room.auto_create: false, so the backend must create
        # the room; with LIVEKIT_ROOM_CONTROL=none the phone gets
        # "requested room does not exist". Streaming off leaves the value as is.
        values["LIVEKIT_ROOM_CONTROL"] = "livekit"
    return values


def update_env_text(text: str, updates: dict[str, str]) -> tuple[str, list[str], list[str]]:
    """Replace managed ``KEY=`` lines in place; append missing keys. Other lines untouched.

    Returns (new_text, changed_keys, added_keys).
    """
    newline = "\r\n" if "\r\n" in text else "\n"
    seen: set[str] = set()
    changed: list[str] = []
    out: list[str] = []
    for line in text.splitlines():
        match = _KEY_LINE.match(line)
        key = match.group(1) if match else None
        if key in updates:
            if key in seen:
                continue  # drop duplicate definitions of a managed key
            seen.add(key)
            new_line = f"{key}={updates[key]}"
            if line.strip() != new_line:
                changed.append(key)
            out.append(new_line)
        else:
            out.append(line)
    added = [k for k in updates if k not in seen]
    if added:
        if out and out[-1].strip():
            out.append("")
        out.append("# Managed by scripts/sync_backend_livekit_env.py")
        out.extend(f"{k}={updates[k]}" for k in added)
    return newline.join(out) + newline, changed, added


def _describe(key: str, value: str) -> str:
    return f"{key}=<redacted>" if key in SECRET_KEYS else f"{key}={value}"


def configured_node_ip(config_path: Path) -> str | None:
    if not config_path.is_file():
        return None
    text = config_path.read_text(encoding="utf-8")
    match = re.search(r'^\s*node_ip:\s*"?([^"\s#]+)"?', text, re.M)
    return match.group(1) if match else None


def sync(
    *,
    lan_ip: str,
    streaming: bool,
    lk_env: Path = LK_ENV,
    root_env: Path = ROOT_ENV,
    dashboard_env: Path = DASHBOARD_ENV,
    lk_config: Path = LK_CONFIG,
    echo: Callable[[str], None] = print,
) -> int:
    if not lk_env.is_file():
        echo(f"MISSING {lk_env} (run scripts/livekit_lan_setup.py first)")
        return 1
    lk = parse_env(lk_env.read_text(encoding="utf-8"))
    for required in ("LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
        if not lk.get(required, "").strip():
            echo(f"MISSING {required} in livekit/.env")
            return 1

    node_ip = configured_node_ip(lk_config)
    if node_ip and node_ip != lan_ip:
        echo(
            f"WARNING livekit.lan.yaml node_ip is {node_ip}, not {lan_ip}: phone video will fail. "
            "Re-run scripts/livekit_lan_setup.py --force and restart LiveKit."
        )

    existed = root_env.is_file()
    original = root_env.read_text(encoding="utf-8") if existed else ""
    current = parse_env(original)
    updates = managed_values(lk, lan_ip, streaming, current.get("CORS_ORIGINS"))
    if not existed:
        updates = {**NEW_FILE_DEFAULTS, **updates}
    text, changed, added = update_env_text(original, updates)
    root_env.write_text(text, encoding="utf-8", newline="")
    echo(f"OK {'updated' if existed else 'created'} {root_env}")
    for key in updates:
        state = "changed" if key in changed else "added" if key in added else "unchanged"
        echo(f"  {_describe(key, updates[key])}  ({state})")

    api_base = f"http://{lan_ip}:8000/api/v1/"
    dash_original = dashboard_env.read_text(encoding="utf-8") if dashboard_env.is_file() else ""
    dash_text, _, _ = update_env_text(dash_original, {"VITE_API_BASE_URL": api_base})
    dashboard_env.parent.mkdir(parents=True, exist_ok=True)
    dashboard_env.write_text(dash_text, encoding="utf-8", newline="")
    echo(f"OK wrote {dashboard_env}  VITE_API_BASE_URL={api_base}")
    echo("Restart uvicorn (and the dashboard dev server) to apply.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Align root .env and dashboard .env.local with livekit/.env."
    )
    parser.add_argument("--lan-ip", help="Host Wi-Fi IPv4 (default: auto-detect)")
    parser.add_argument(
        "--streaming",
        choices=("on", "off"),
        default="off",
        help="MEDIA_STREAMING_ENABLED (default: off)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    lan_ip = resolve_lan_ip(args.lan_ip)
    if lan_ip is None:
        return 2
    return sync(
        lan_ip=lan_ip,
        streaming=args.streaming == "on",
        lk_env=LK_ENV,
        root_env=ROOT_ENV,
        dashboard_env=DASHBOARD_ENV,
        lk_config=LK_CONFIG,
    )


if __name__ == "__main__":
    raise SystemExit(main())
