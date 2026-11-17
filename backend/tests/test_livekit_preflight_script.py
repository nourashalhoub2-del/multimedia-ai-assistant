"""Task 53 — unit tests for scripts/livekit_preflight.py logic (not LAN proof)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.livekit_preflight import classify_host, parse_ws_url, ws_upgrade  # noqa: E402


def test_parse_ws_url_defaults_port() -> None:
    host, port, scheme = parse_ws_url("ws://192.168.1.10")
    assert host == "192.168.1.10" and port == 80 and scheme == "ws"


def test_parse_ws_url_explicit_port() -> None:
    host, port, _ = parse_ws_url("wss://192.168.1.10:7880")
    assert host == "192.168.1.10" and port == 7880


def test_classify_loopback_vs_lan() -> None:
    assert classify_host("127.0.0.1") == "loopback"
    assert classify_host("192.168.0.5") == "private_lan"


def test_ws_upgrade_accepts_rtc_401_as_signaling_reachable() -> None:
    """LiveKit returns 401 without a JWT; preflight must not treat that as failure."""
    import socket
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path.startswith("/rtc"):
                self.send_response(401)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"invalid authorization token")
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"OK")

        def log_message(self, *_args) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        ok, note = ws_upgrade("127.0.0.1", port, False, path="/rtc")
        assert ok is True
        assert note == "signaling_auth_required"
    finally:
        server.shutdown()


def test_phone_test_rejects_loopback_exit_code(monkeypatch: pytest.MonkeyPatch) -> None:
    import scripts.livekit_preflight as preflight

    argv = ["livekit_preflight.py", "ws://127.0.0.1:7880", "--phone-test"]
    monkeypatch.setattr(sys, "argv", argv)
    assert preflight.main() == 3
