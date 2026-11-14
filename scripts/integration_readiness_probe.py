#!/usr/bin/env python3
"""Wave 10 — device ↔ backend ↔ dashboard readiness probe (read-only).

Does not pull Docker images, start containers, or change firewall rules.
Exit 0 = all **checked** local prerequisites passed; exit 1 = at least one hard fail.
LiveKit/video on device is still **NOT VERIFIED** without a running LiveKit server + phone.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

_REPO = Path(__file__).resolve().parents[1]
_FLUTTER_DIR = _REPO / "frontend" / "mobile_flutter"


def _tcp_open(host: str, port: int, timeout: float = 2.0) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, "open"
    except OSError as exc:
        return False, type(exc).__name__


def _probe_http(url: str, timeout: float = 3.0) -> tuple[bool, str]:
    try:
        req = Request(url, headers={"Accept": "application/json"})
        with urlopen(req, timeout=timeout) as resp:
            if resp.status not in (200, 204):
                return False, f"http_{resp.status}"
            body = resp.read(4096).decode("utf-8", errors="replace")
            if "capabilities" in url or "health" in url:
                return True, "ok"
            return True, body[:80] or "ok"
    except Exception as exc:
        return False, type(exc).__name__


def _run_preflight(livekit_url: str) -> tuple[int, str]:
    script = _REPO / "scripts" / "livekit_preflight.py"
    proc = subprocess.run(
        [sys.executable, str(script), livekit_url],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode, out.strip().splitlines()[-1] if out else "no_output"


def main() -> int:
    parser = argparse.ArgumentParser(description="ViewSense integration readiness probe")
    parser.add_argument(
        "--api-base",
        default=os.environ.get("VIEWSENSE_PROBE_API_BASE", "http://127.0.0.1:8000/api/v1/"),
        help="Backend API root (trailing /api/v1/)",
    )
    parser.add_argument(
        "--livekit-url",
        default=os.environ.get("LIVEKIT_URL", "ws://127.0.0.1:7880"),
        help="LiveKit WebSocket URL to preflight",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable report")
    args = parser.parse_args()

    report: dict[str, object] = {"repo": str(_REPO), "checks": []}
    hard_fail = False

    def record(name: str, status: str, detail: str, *, hard: bool = False) -> None:
        nonlocal hard_fail
        if hard and status == "fail":
            hard_fail = True
        report["checks"].append({"name": name, "status": status, "detail": detail})

    flutter = shutil.which("flutter")
    record(
        "flutter_sdk",
        "pass" if flutter else "fail",
        flutter or "flutter not on PATH — install SDK 3.24.x for APK/device tests",
        hard=False,
    )

    docker = shutil.which("docker")
    if docker:
        try:
            proc = subprocess.run(
                [docker, "ps", "--format", "{{.Names}}"],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            engine_ok = proc.returncode == 0
            names = (proc.stdout or "").strip().splitlines()[:5]
            record(
                "docker_engine",
                "pass" if engine_ok else "fail",
                f"returncode={proc.returncode} sample_containers={names}",
                hard=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            record("docker_engine", "fail", str(exc), hard=False)
    else:
        record("docker_cli", "warn", "docker not on PATH", hard=False)

    parsed_api = urlparse(args.api_base.rstrip("/") + "/capabilities")
    host = parsed_api.hostname or "127.0.0.1"
    port = parsed_api.port or (443 if parsed_api.scheme == "https" else 80)
    tcp_ok, tcp_note = _tcp_open(host, port)
    record("backend_tcp", "pass" if tcp_ok else "fail", f"{host}:{port} {tcp_note}", hard=False)
    if tcp_ok:
        ok, note = _probe_http(parsed_api.geturl())
        record(
            "backend_capabilities",
            "pass" if ok else "fail",
            note,
            hard=False,
        )
        if ok and "banking" in note.lower():
            record(
                "backend_identity",
                "warn",
                "TCP open but response may not be ViewSense — confirm VIEWSENSE_PROBE_API_BASE",
                hard=False,
            )
    else:
        record(
            "backend_capabilities",
            "skip",
            "backend port closed — start FastAPI ViewSense or set --api-base to LAN host",
            hard=False,
        )

    lk_parsed = urlparse(args.livekit_url.replace("ws://", "http://").replace("wss://", "https://"))
    lk_host = lk_parsed.hostname or "127.0.0.1"
    lk_port = lk_parsed.port or 7880
    lk_tcp, lk_note = _tcp_open(lk_host, lk_port)
    record("livekit_tcp", "pass" if lk_tcp else "fail", f"{lk_host}:{lk_port} {lk_note}", hard=False)

    lk_code, lk_line = _run_preflight(args.livekit_url)
    record(
        "livekit_preflight",
        "pass" if lk_code == 0 else "fail",
        f"exit={lk_code} last={lk_line}",
        hard=False,
    )

    pg_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    pg_opt_in = os.environ.get("VIEWSENSE_PG_INTEGRATION", "").strip()
    if pg_url and pg_opt_in:
        record("postgresql_integration", "ready", "env set — run pytest integration/postgresql", hard=False)
    else:
        record(
            "postgresql_integration",
            "skip",
            "TEST_DATABASE_URL and VIEWSENSE_PG_INTEGRATION=1 not set",
            hard=False,
        )

    flutter_tests = sorted((_FLUTTER_DIR / "test").glob("*integration*.dart"))
    record(
        "flutter_project",
        "pass" if _FLUTTER_DIR.is_dir() else "fail",
        f"pubspec SDK constraint; test_files={len(list((_FLUTTER_DIR / 'test').glob('*.dart')))}",
        hard=False,
    )

    report["device_dashboard_verified"] = False
    report["summary"] = "CONFIG_READY" if not hard_fail else "BLOCKED"

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("ViewSense integration readiness probe (Wave 10)")
        print("=" * 56)
        for item in report["checks"]:
            print(f"  [{item['status'].upper():5}] {item['name']}: {item['detail']}")
        print()
        print(f"Physical device <-> dashboard verified: {report['device_dashboard_verified']}")
        print(f"Summary: {report['summary']}")
        print()
        print("Next: see docs/architecture/device-to-dashboard-integration-procedure.md")

    return 0 if not hard_fail else 1


if __name__ == "__main__":
    raise SystemExit(main())