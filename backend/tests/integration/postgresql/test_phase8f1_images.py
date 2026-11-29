"""Exact unavailable-image reasons using owned PostgreSQL test sessions."""
from datetime import timedelta
import pytest
from tests.integration.postgresql.test_private_image_storage import images_world  # noqa: F401

pytestmark = pytest.mark.postgresql


@pytest.mark.parametrize("case,reason", [
    ("no_jpeg", "historical_jpeg_not_stored"),
    ("consent", "historical_image_consent_required"),
    ("deleted", "historical_image_deleted_or_blocked"),
    ("expired", "historical_image_expired"),
    ("capture", "historical_capture_mismatch"),
    ("quality", "historical_capture_quality_rejected"),
    ("detection", "historical_detection_not_ok"),
])
def test_exact_image_reason(images_world, case, reason):
    w = images_world
    ev = w.seed()
    if case not in ("no_jpeg", "quality", "detection"): assert w.images.store(ev, w.preview)
    if case in ("quality", "detection"):
        if case == "quality": ev.provenance.quality_issues = ["severe_blur"]
        else: ev.provenance.detection.status = "failed"
        from tests.integration.postgresql.test_private_image_storage import TTL
        assert w.memory.refresh(ev, retention=TTL, now=w.clock())
    capture = ev.captured_at
    if case == "consent": w.consent(image_storage=False)
    elif case == "deleted": w.images.delete(ev.session_id, ev.frame_id)
    elif case == "expired": w.clock.advance(180)
    elif case == "capture": capture += timedelta(seconds=1)
    actual = w.images.diagnose_unavailable(ev.session_id, observation_id=ev.frame_id, captured_at=capture)
    assert actual == reason
    assert w.images.read_snapshot(ev.session_id, ev.frame_id, capture) is None
