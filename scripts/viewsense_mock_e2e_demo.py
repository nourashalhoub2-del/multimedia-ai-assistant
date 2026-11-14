#!/usr/bin/env python3
"""ViewSense Task 68 — reproducible mock end-to-end API walkthrough.

**NOT real AI inference.** Modes:

- **inprocess** (default): FastAPI TestClient + synthetic frame injection.
- **http**: ``--api-base http://127.0.0.1:8000/api/v1`` against a running API
  (no frame injection; steps 5–6 skipped).

No Docker pulls or model downloads.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
_BACKEND = _REPO / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))
if str(_REPO / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO / "scripts"))

from viewsense_demo_steps import run_steps  # noqa: E402

_BANNER = """
==================================================================
  ViewSense MOCK E2E DEMO (Task 68) - synthetic / mock only
  No real STT, TTS, YOLO, OCR, CLIP, or VLM inference claimed.
==================================================================
"""


def _apply_demo_defaults() -> None:
    """Process env for CLI runs only — never import this module via exec_module in pytest."""
    os.environ.setdefault("APP_ENV", "development")
    os.environ.setdefault("SESSION_AUTH_MODE", "enforced")
    os.environ.setdefault("VLM_PROVIDER", "grounded")


def run_inprocess() -> int:
    _apply_demo_defaults()
    print(_BANNER.strip())
    print("Mode: inprocess (TestClient)")
    from app.api.deps import get_memory_store
    from app.config import get_settings
    from app.main import create_app
    from app.services.storage.memory_store import MemoryStore
    from fastapi.testclient import TestClient

    get_settings.cache_clear()
    memory_store = MemoryStore()
    app = create_app()
    app.dependency_overrides[get_memory_store] = lambda: memory_store
    with TestClient(app, base_url="http://test/api/v1") as client:
        code = run_steps(client, memory_store=memory_store, http_mode=False)
    if code == 0:
        print("\n=== DEMO COMPLETE (mock/synthetic only) ===\n")
    return code


def run_http(api_base: str) -> int:
    print(_BANNER.strip())
    print(f"Mode: http ({api_base})")
    try:
        import httpx
    except ImportError:
        print("  [FAIL] httpx required for --api-base mode (pip install httpx)", file=sys.stderr)
        return 1
    base = api_base.rstrip("/")
    if not base.endswith("/api/v1"):
        print("  [FAIL] --api-base must end with /api/v1", file=sys.stderr)
        return 1
    with httpx.Client(base_url=base, timeout=30.0) as client:
        code = run_steps(client, memory_store=None, http_mode=True)
    if code == 0:
        print("\n=== DEMO COMPLETE (HTTP API, mock-labelled) ===\n")
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ViewSense Task 68 mock E2E demo")
    parser.add_argument(
        "--api-base",
        default=None,
        help="Optional running API root, e.g. http://127.0.0.1:8000/api/v1",
    )
    args = parser.parse_args(argv)
    if args.api_base:
        return run_http(args.api_base)
    return run_inprocess()


if __name__ == "__main__":
    sys.exit(main())
