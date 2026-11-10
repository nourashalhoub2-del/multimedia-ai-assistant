"""Log redaction: unit tests on uvicorn-shaped records + a REAL uvicorn process.

The subprocess test starts uvicorn on 127.0.0.1 (random free port), makes real
HTTP requests carrying a session UUID and a credential, and inspects the
server's actual access-log output.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import pytest

from app.core.log_redaction import RedactingFilter, redact_path, redact_text

SID = "6f1c5b0e-4a7d-4c1a-9b2e-0d3f8a6c1e22"


def test_redact_path_keeps_route_shape() -> None:
    assert redact_path(f"/api/v1/sessions/{SID}/frames") == "/api/v1/sessions/:id/frames"
    assert redact_path(f"/api/v1/frames?session_id={SID}&limit=20&cursor=2026|{SID}") == (
        "/api/v1/frames?session_id=<redacted>&limit=<redacted>&cursor=<redacted>"
    )
    assert redact_path("/api/v1/health") == "/api/v1/health"
    assert redact_path("/x?garbage") == "/x?garbage=<redacted>"


def test_redact_text_hides_credentials_and_ids() -> None:
    text = redact_text(f"token vs_abcdefghijklmnopqrstuv for {SID}")
    assert "vs_abcdef" not in text and SID not in text and "vs_<redacted>" in text


def test_filter_rewrites_uvicorn_access_record() -> None:
    record = logging.LogRecord(
        "uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", f"/api/v1/sessions/{SID}?x=1", "1.1", 200), None,
    )
    assert RedactingFilter().filter(record) is True
    message = record.getMessage()
    assert SID not in message and '"GET /api/v1/sessions/:id?x=<redacted> HTTP/1.1" 200' in message


def test_filter_never_drops_or_crashes() -> None:
    record = logging.LogRecord("app.x", logging.INFO, __file__, 1, "value %s", (object(),), None)
    assert RedactingFilter().filter(record) is True


def test_app_child_loggers_are_covered(monkeypatch) -> None:
    from app.config import get_settings
    from app.main import create_app

    get_settings.cache_clear()
    create_app()
    for name in ("uvicorn.access", "app.services.sessions.cleanup", "app.core.handlers"):
        assert any(isinstance(f, RedactingFilter) for f in logging.getLogger(name).filters), name
    get_settings.cache_clear()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_real_uvicorn_access_log_is_redacted(tmp_path: Path) -> None:
    port = _free_port()
    backend = Path(__file__).resolve().parents[1]
    env = {**os.environ, "APP_ENV": "development", "SESSION_AUTH_MODE": "enforced", "PYTHONUNBUFFERED": "1"}
    log_path = tmp_path / "uvicorn.log"
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port),
             "--no-proxy-headers"],
            cwd=backend, env=env, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            base = f"http://127.0.0.1:{port}/api/v1"
            for _ in range(100):
                try:
                    urllib.request.urlopen(base + "/health", timeout=0.5).read()
                    break
                except (urllib.error.URLError, ConnectionError, TimeoutError):
                    time.sleep(0.1)
            else:
                pytest.fail("uvicorn did not start")
            target = str(uuid.uuid4())
            fake_token = "vs_" + "A" * 40
            for path in (f"/sessions/{target}", f"/frames?session_id={target}&limit=5"):
                req = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {fake_token}"})
                try:
                    urllib.request.urlopen(req, timeout=2).read()
                except urllib.error.HTTPError as exc:
                    assert exc.code == 401
        finally:
            proc.terminate()
            proc.wait(timeout=10)
    output = log_path.read_text(encoding="utf-8", errors="replace")
    assert "/api/v1/sessions/:id" in output and "session_id=<redacted>" in output
    assert target not in output and fake_token not in output
