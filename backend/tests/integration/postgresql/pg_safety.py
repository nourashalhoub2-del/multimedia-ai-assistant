"""PostgreSQL integration safety gates (Wave 9). Fail closed by default."""

from __future__ import annotations

import hashlib
import os
from urllib.parse import urlparse


def _integration_opt_in() -> bool:
    return os.environ.get("VIEWSENSE_PG_INTEGRATION", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def assert_pg_integration_allowed(url: str) -> None:
    """Raises RuntimeError or pytest.skip upstream when misconfigured."""
    if not _integration_opt_in():
        raise RuntimeError(
            "VIEWSENSE_PG_INTEGRATION=1 is required before destructive PostgreSQL tests"
        )
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    db_name = (parsed.path or "").lstrip("/").split("/", 1)[0].lower()
    if not db_name or "test" not in db_name:
        raise RuntimeError(
            f"TEST_DATABASE_URL must use a disposable database name containing 'test' (got {db_name!r})"
        )
    allowed_raw = os.environ.get(
        "VIEWSENSE_TEST_DB_ALLOWED_HOSTS", "127.0.0.1,localhost,::1"
    )
    allowed = {h.strip().lower() for h in allowed_raw.split(",") if h.strip()}
    if host not in allowed:
        raise RuntimeError(
            f"TEST_DATABASE_URL host {host!r} is not in VIEWSENSE_TEST_DB_ALLOWED_HOSTS"
        )
    expected = hashlib.sha256(f"{host}/{db_name}".encode()).hexdigest()[:16]
    provided = os.environ.get("VIEWSENSE_TEST_DB_FINGERPRINT", "").strip()
    if not provided:
        raise RuntimeError(
            "VIEWSENSE_TEST_DB_FINGERPRINT is required. Run: "
            "python scripts/pg_test_fingerprint.py (with TEST_DATABASE_URL set)"
        )
    if provided != expected:
        raise RuntimeError(
            "VIEWSENSE_TEST_DB_FINGERPRINT does not match TEST_DATABASE_URL identity"
        )


def compute_fingerprint(url: str) -> str:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    db_name = (parsed.path or "").lstrip("/").split("/", 1)[0].lower()
    return hashlib.sha256(f"{host}/{db_name}".encode()).hexdigest()[:16]