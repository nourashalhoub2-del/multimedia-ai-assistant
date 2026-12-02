"""Task 68 — mock demo script smoke (in-process, no network)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app

_REPO = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from viewsense_demo_steps import run_steps  # noqa: E402


def test_mock_e2e_demo_script_exits_zero() -> None:
    script = _REPO / "scripts" / "viewsense_mock_e2e_demo.py"
    proc = subprocess.run(
        [sys.executable, str(script)],
        cwd=str(_REPO),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_http_mode_skips_evidence_injection() -> None:
    get_settings.cache_clear()
    app = create_app()

    class _HttpShim:
        def __init__(self, tc: TestClient) -> None:
            self._tc = tc

        def get(self, path: str, **kwargs):  # noqa: ANN003
            return self._tc.get(f"/api/v1{path}", **kwargs)

        def post(self, path: str, **kwargs):  # noqa: ANN003
            return self._tc.post(f"/api/v1{path}", **kwargs)

        def delete(self, path: str, **kwargs):  # noqa: ANN003
            return self._tc.delete(f"/api/v1{path}", **kwargs)

    with TestClient(app) as tc:
        assert run_steps(_HttpShim(tc), memory_store=None, http_mode=True) == 0


def test_demo_http_smoke_does_not_pollute_vlm_provider_env() -> None:
    """Regression: exec_module on the demo CLI used to set VLM_PROVIDER=grounded globally."""
    before = os.environ.get("VLM_PROVIDER")
    test_http_mode_skips_evidence_injection()
    after = os.environ.get("VLM_PROVIDER")
    assert after == before
