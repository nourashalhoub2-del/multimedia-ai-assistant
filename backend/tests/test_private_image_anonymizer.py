"""Synthetic pixels only; no private images or face identities."""
import cv2
import numpy as np
import pytest

from app.config import Settings
from app.schemas.sessions import ConsentInput
from app.services.vision.image_anonymizer import LocalImageAnonymizer
from tests.fixtures.evidence import sample_pipeline_evidence


def synthetic_image():
    return np.random.default_rng(7).integers(40, 240, (48, 64, 3), dtype=np.uint8)


def test_storage_defaults_and_broad_media_still_forbidden():
    assert not Settings(_env_file=None).private_image_storage_enabled
    assert not ConsentInput(policy_version="test").image_storage
    with pytest.raises(ValueError):
        ConsentInput(policy_version="test", media_persistence=True)


def test_bundled_local_face_assets_load():
    anonymizer = LocalImageAnonymizer()
    assert anonymizer._faces(np.zeros((48, 64), dtype=np.uint8)) == []
    assert all(not detector.empty() for detector in anonymizer._detectors)


def test_face_pixels_blurred_before_compressed_encoding(monkeypatch):
    ev = sample_pipeline_evidence()
    pixels = synthetic_image()
    original = pixels.copy()
    anonymizer = LocalImageAnonymizer()
    monkeypatch.setattr(anonymizer, "_faces", lambda gray: [(20, 12, 20, 20)])
    jpeg = anonymizer.anonymize(ev, (pixels.tobytes(), 64, 48))
    assert jpeg.startswith(b"\xff\xd8") and len(jpeg) < 200_000
    decoded = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape == (48, 64, 3)
    assert decoded[12:32, 20:40].std() < original[12:32, 20:40].std()/3
    assert np.array_equal(pixels, original)  # live pixels are untouched
    assert b"Exif" not in jpeg


@pytest.mark.parametrize("case", ["dark", "empty", "no_evidence", "quality", "failed", "dimensions",
                                  "person_no_face", "person_wrong_face", "invalid_face"])
def test_unusable_or_unresolved_people_are_not_encoded(monkeypatch, case):
    ev = sample_pipeline_evidence()
    pixels = synthetic_image()
    faces = []
    if case == "dark":
        pixels[:] = 0
    elif case == "empty":
        pixels[:] = 128
    elif case == "no_evidence":
        ev.detections, ev.ocr_lines = [], []
    elif case == "quality":
        ev.provenance.quality_issues = ["image_blurry"]
    elif case == "failed":
        ev.provenance.detection.status = "failed"
    elif case == "dimensions":
        ev.provenance.processed_width = 128
    elif case.startswith("person"):
        ev.detections[0].label = "person"
        if case == "person_wrong_face":
            faces = [(0, 0, 5, 5)]
    elif case == "invalid_face":
        faces = [(-1, 2, 10, 10)]
    anonymizer = LocalImageAnonymizer()
    monkeypatch.setattr(anonymizer, "_faces", lambda gray: faces)
    assert anonymizer.anonymize(ev, (pixels.tobytes(), 64, 48)) is None


def test_person_with_localized_face_is_blurred(monkeypatch):
    ev = sample_pipeline_evidence()
    ev.detections[0].label = "person"
    anonymizer = LocalImageAnonymizer()
    monkeypatch.setattr(anonymizer, "_faces", lambda gray: [(22, 16, 12, 12)])
    assert anonymizer.anonymize(ev, (synthetic_image().tobytes(), 64, 48))


def test_detector_or_encoding_failure_propagates_to_fail_closed_storage(monkeypatch):
    ev = sample_pipeline_evidence()
    anonymizer = LocalImageAnonymizer()
    monkeypatch.setattr(anonymizer, "_faces", lambda gray: (_ for _ in ()).throw(RuntimeError("missing asset")))
    with pytest.raises(RuntimeError):
        anonymizer.anonymize(ev, (synthetic_image().tobytes(), 64, 48))


def test_private_worker_is_bounded_and_snapshots_metadata(monkeypatch):
    import threading
    from app.services.storage.private_images import PrivateImageStorage

    service = PrivateImageStorage(lambda: None)
    started, release = threading.Event(), threading.Event()
    saved = []

    def blocked_store(evidence, preview):
        started.set()
        release.wait(5)
        saved.append(evidence.detections[0].label)

    monkeypatch.setattr(service, "store", blocked_store)
    ev = sample_pipeline_evidence()
    try:
        assert service.submit(ev, (synthetic_image().tobytes(), 64, 48))
        assert started.wait(2)
        ev.detections[0].label = "changed"
        assert not service.submit(ev, (synthetic_image().tobytes(), 64, 48))
    finally:
        release.set()
        service.close()
    assert saved == ["door"]


def test_optional_image_lane_skips_duplicate_ingestion(similarity_client, fake_clock):
    from app.api.deps import get_frame_ingestion
    from tests.test_image_similarity_ingest import _png, _send, _start

    client, mono = similarity_client["client"], similarity_client["mono"]
    ingestion = client.app.dependency_overrides[get_frame_ingestion]()
    submitted = []

    class Images:
        def submit(self, evidence, preview):
            # Warnings already observed this capture; same live pixel dimensions.
            assert similarity_client["alerts"].observed[-1] == evidence.frame_id
            assert preview[1:] == (evidence.provenance.processed_width, evidence.provenance.processed_height)
            submitted.append(evidence.frame_id)

    ingestion._image_storage = Images()
    sid, token = _start(client)
    base = _png((40, 90, 120))
    first = _send(client, sid, token, base, fake_clock, mono)
    _send(client, sid, token, base, fake_clock, mono)  # exact duplicate
    fake_clock.advance(1)
    _send(client, sid, token, _png((41, 91, 121)), fake_clock, mono)  # near duplicate
    assert list(map(str, submitted)) == [first["frame_id"]]


# Reuse the existing synthetic ingestion setup, without extending its behavior.
from tests.test_image_similarity_ingest import similarity_client  # noqa: E402,F401
