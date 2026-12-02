"""Safety guard for TEST_DATABASE_URL (Wave 8–9)."""

from __future__ import annotations

import pytest

from tests.integration.postgresql.pg_safety import assert_pg_integration_allowed, compute_fingerprint


def test_fingerprint_stable() -> None:
    url = "postgresql://u:p@127.0.0.1:5432/viewsense_test"
    assert compute_fingerprint(url) == compute_fingerprint(url)


def test_rejects_without_opt_in(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIEWSENSE_PG_INTEGRATION", raising=False)
    with pytest.raises(RuntimeError, match="VIEWSENSE_PG_INTEGRATION"):
        assert_pg_integration_allowed("postgresql://u:p@127.0.0.1:5432/viewsense_test")


def test_rejects_production_like_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIEWSENSE_PG_INTEGRATION", "1")
    monkeypatch.setenv("VIEWSENSE_TEST_DB_FINGERPRINT", "dummy")
    with pytest.raises(RuntimeError, match="test"):
        assert_pg_integration_allowed("postgresql://u:p@127.0.0.1:5432/viewsense")


def test_rejects_unknown_host(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIEWSENSE_PG_INTEGRATION", "1")
    url = "postgresql://u:p@10.0.0.99:5432/viewsense_test"
    fp = compute_fingerprint(url)
    monkeypatch.setenv("VIEWSENSE_TEST_DB_FINGERPRINT", fp)
    with pytest.raises(RuntimeError, match="ALLOWED_HOSTS"):
        assert_pg_integration_allowed(url)


def test_accepts_when_fully_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIEWSENSE_PG_INTEGRATION", "1")
    url = "postgresql://u:p@127.0.0.1:5432/viewsense_test"
    monkeypatch.setenv("VIEWSENSE_TEST_DB_FINGERPRINT", compute_fingerprint(url))
    assert_pg_integration_allowed(url)