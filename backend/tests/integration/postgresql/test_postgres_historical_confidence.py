"""Physical book confidence replay through PostgreSQL and authenticated HTTP."""
from datetime import timedelta

import pytest

from tests.integration.postgresql.test_historical_book_retrieval import world, ask, dashboard  # noqa: F401
from tests.integration.postgresql.test_visual_retention_integrity import setup_memory  # noqa: F401

pytestmark = pytest.mark.postgresql


@pytest.mark.parametrize("language,question", [("en", "Did you see a book before?"), ("ar", "هل رأيت كتاب سابقاً؟")])
def test_physical_confidences_with_dark_camera_and_expiry(world, language, question):
    w = world
    confidences = [.47862520813941956, .35352563858032227, .3658362627029419,
                   .4710923135280609, .40730714797973633]
    books = [w.seed(offset, "book", confidence=confidence)
             for offset, confidence in zip([0, 2.353814, 3.527004, 6.432809, 61.385620], confidences)]
    w.seed(99, quality=["image_too_dark", "image_blurry"])
    for elapsed in (130.882254, 153.847148, 168.259782):
        w.clock.now = w.start + timedelta(seconds=elapsed)
        assert len(dashboard(w)) == 5
        answer = ask(w, question, language)
        assert answer["uncertainty"]["reason_code"] == "historical_object_possible"
        assert answer["uncertainty"]["level"] == "high"
        assert [r["frame_id"] for r in answer["evidence_refs"]] == [str(books[0].frame_id)]
    w.clock.now = w.start + timedelta(seconds=242)
    assert dashboard(w) == []
    expired = ask(w, question, language)
    assert expired["uncertainty"]["reason_code"] != "historical_object_possible"
    assert not {str(b.frame_id) for b in books} & {r["frame_id"] for r in expired["evidence_refs"]}


def test_foreign_weak_book_does_not_answer(world):
    w = world
    w.seed(0, "book", confidence=.407307, owner=w.other)
    w.seed(20, "chair")
    w.clock.advance(81)
    assert dashboard(w) == []
    answer = ask(w)
    assert answer["uncertainty"]["reason_code"] != "historical_object_possible"
    assert all("book" not in r["detection_labels"] for r in answer["evidence_refs"])
