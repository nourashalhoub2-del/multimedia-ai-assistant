#!/usr/bin/env python3
"""Print VIEWSENSE_TEST_DB_FINGERPRINT for an approved disposable TEST_DATABASE_URL."""

from __future__ import annotations

import hashlib
import os
import sys
from urllib.parse import urlparse


def fingerprint(url: str) -> str:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    db = (parsed.path or "").lstrip("/").split("/", 1)[0].lower()
    if not db or "test" not in db:
        raise SystemExit("Database name must contain 'test'")
    return hashlib.sha256(f"{host}/{db}".encode()).hexdigest()[:16]


def main() -> int:
    url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not url:
        print("TEST_DATABASE_URL is not set", file=sys.stderr)
        return 2
    fp = fingerprint(url)
    print(f"VIEWSENSE_TEST_DB_FINGERPRINT={fp}")
    print(f"# host={(urlparse(url).hostname or '').lower()} db={(urlparse(url).path or '').strip('/')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())