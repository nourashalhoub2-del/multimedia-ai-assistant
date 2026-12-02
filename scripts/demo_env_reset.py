#!/usr/bin/env python3
"""Edit the allowlisted local demo gates in the repo-root ``.env``.

Used by ``scripts/demo_stop.ps1``. Edits ONLY the keys in ``SAFE_VALUES`` (other lines,
comments and order are kept; a missing key is appended) and prints what changed.
These keys hold no secrets, and no other key's value is ever printed.

    python scripts/demo_env_reset.py              # repo-root .env
    python scripts/demo_env_reset.py --vision-on  # enable ingest + sampler only
    python scripts/demo_env_reset.py --env PATH   # another file (tests)
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from sync_backend_livekit_env import ROOT_ENV, parse_env, update_env_text  # noqa: E402

SAFE_VALUES: dict[str, str] = {
    "VOICE_QUESTIONS_ENABLED": "false",
    "STT_PROVIDER": "none",
    "VLM_PROVIDER": "mock",
    "FRAME_INGESTION_ENABLED": "false",
    "LIVEKIT_FRAME_SAMPLER_ENABLED": "false",
}
VISION_VALUES: dict[str, str] = {
    "FRAME_INGESTION_ENABLED": "true",
    "LIVEKIT_FRAME_SAMPLER_ENABLED": "true",
}
_ALLOWED_KEYS = frozenset(SAFE_VALUES)


def reset_env_text(text: str) -> tuple[str, list[tuple[str, str | None, str]]]:
    """Return (new_text, [(key, old_value_or_None, new_value), ...]) for keys that changed."""
    return set_demo_env_text(text, SAFE_VALUES)


def set_demo_env_text(
    text: str, values: dict[str, str]
) -> tuple[str, list[tuple[str, str | None, str]]]:
    """Edit only non-secret demo gates and report their old and new values."""
    if not values or not set(values).issubset(_ALLOWED_KEYS):
        raise ValueError("only allowlisted non-secret demo gates may be edited")
    before = parse_env(text)
    new_text, changed, added = update_env_text(text, values)
    changes: list[tuple[str, str | None, str]] = []
    for key, value in values.items():
        if key in added:
            changes.append((key, None, value))
        elif key in changed and before.get(key) != value:
            changes.append((key, before.get(key), value))
    if not changes:
        return text, []  # leave the file byte-for-byte untouched
    return new_text, changes


def reset_env_file(path: Path, echo: Callable[[str], None] = print) -> int:
    if not path.is_file():
        echo(f"No {path.name} at {path}; nothing to reset.")
        return 0
    return set_demo_env_file(path, SAFE_VALUES, action="reset", echo=echo)


def set_demo_env_file(
    path: Path,
    values: dict[str, str],
    *,
    action: str,
    echo: Callable[[str], None] = print,
) -> int:
    if not path.is_file():
        echo(f"ERROR {path.name} not found at {path}; refusing to create it.")
        return 1
    original = path.read_text(encoding="utf-8")
    text, changes = set_demo_env_text(original, values)
    if not changes:
        echo(f"OK {path.name}: requested demo gates already set.")
        return 0
    path.write_text(text, encoding="utf-8", newline="")
    echo(f"OK {action} {path.name}:")
    for key, old, new in changes:
        echo(f"  {key}: {'(missing)' if old is None else old} -> {new}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Edit allowlisted local demo gates in .env.")
    parser.add_argument("--env", type=Path, default=ROOT_ENV, help="Path to the .env file (default: repo root)")
    parser.add_argument("--vision-on", action="store_true", help="Enable frame ingest and LiveKit sampling")
    args = parser.parse_args(argv)
    if args.vision_on:
        return set_demo_env_file(args.env, VISION_VALUES, action="enabled vision in", echo=print)
    return reset_env_file(args.env)


if __name__ == "__main__":
    raise SystemExit(main())
