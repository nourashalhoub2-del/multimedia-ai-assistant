"""Short-window quality choice and grounded degradation, using derived fixtures."""
from datetime import timedelta
from uuid import uuid4

import pytest

from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.schemas.evidence import AnalysisRun, EvidenceProvenance, FrameEvidence, BoundingBox, ObjectDetection
from app.schemas.questions import QuestionCreate
from app.config import Settings
from app.services.grounding.evidence import select_evidence
from app.services.questions.question_service import QuestionService
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vision.decoder import FrameQuality
from tests.test_proactive_alerts import Clock


def evidence(clock, age=0, sharpness=.1, blurry=False, detected=True):
    return EvidenceFrame(frame_id=uuid4(), captured_at=clock()-timedelta(seconds=age), sharpness=sharpness,
        detection_status="ok", quality_issues=["image_blurry"] if blurry else [],
        detections=[ObjectDetection(label="chair", confidence=.9,
          bbox=BoundingBox(x_min=.1,y_min=.1,x_max=.6,y_max=.9))] if detected else [])


def test_sharpest_usable_capture_within_two_seconds_wins_without_borrowing_older_frames():
    clock = Clock()
    latest = evidence(clock, sharpness=.01, blurry=True, detected=False)
    recent = evidence(clock, age=1, sharpness=.2)
    old = evidence(clock, age=3, sharpness=.9)
    assert select_evidence([latest,recent,old], intent="scene", now=clock()).current[0].frame_id == recent.frame_id
    assert select_evidence([latest,old], intent="scene", now=clock()).current[0].frame_id == latest.frame_id


def test_blurry_capture_with_detections_is_usable_even_if_empty_capture_is_sharper():
    clock = Clock()
    empty = evidence(clock, sharpness=.05, blurry=True, detected=False)
    usable = evidence(clock, age=1, sharpness=.02, blurry=True)
    assert select_evidence([empty,usable], intent="scene", now=clock()).current[0].frame_id == usable.frame_id


@pytest.mark.parametrize("language,question,caveat", [("en", "what is in front of me", "The image is a bit blurry."),
    ("ar", "ماذا أمامي", "الصورة غير واضحة قليلاً.")])
def test_blurry_detections_are_described_with_caveat_but_all_empty_blurry_captures_abstain(language, question, caveat):
    clock = Clock()
    sid = uuid4()
    provider = GroundedTemplateProvider(clock=clock)
    item = evidence(clock, sharpness=.02, blurry=True)
    context = QuestionContext(session_id=sid, question_text=question, language=language, evidence_frames=[item])
    answer = provider.generate_answer(context)
    assert caveat in answer.answer_text
    assert answer.evidence_refs[0].detection_labels == ["chair"]
    empty = item.model_copy(update={"detections": []})
    abstain = provider.generate_answer(context.model_copy(update={"evidence_frames": [empty]}))
    assert abstain.uncertainty.reason_code == "image_blurry"


def test_blur_threshold_is_configurable_with_the_original_default():
    assert FrameQuality(.5,.07,.8).blurry
    assert not FrameQuality(.5,.07,.8,blur_min_sharpness=.06).blurry
    assert Settings(_env_file=None).vision_blur_min_sharpness == .08


def test_question_service_bypasses_generation_for_blurry_detections(memory_store):
    clock = Clock()
    sid = uuid4()
    source = evidence(clock, sharpness=.02, blurry=True)
    frame = FrameEvidence(frame_id=source.frame_id, session_id=sid, captured_at=source.captured_at,
        detections=source.detections, provenance=EvidenceProvenance(pipeline_version="test", processed_width=10,
          processed_height=10, sharpness=.02, quality_issues=["image_blurry"],
          detection=AnalysisRun(provider="test",status="ok"), ocr=AnalysisRun(provider="none",status="skipped")))
    class Provider:
        def generate_answer(self, context):
            pytest.fail("blurry detections reached generation")
    service = QuestionService(store=memory_store, vlm=Provider(), clock=clock,
        settings=Settings(_env_file=None,VLM_PROVIDER="local_smol"), current_frames=lambda session: [frame])
    result = service.answer_question(QuestionCreate(session_id=sid,question_text="what is in front of me",language="en"))
    assert "The image is a bit blurry." in result.answer_text


def test_ingestion_logs_numeric_session_sharpness_once_per_capture(frame_client, ingestion, fake_clock, caplog):
    # Importing these fixtures below registers the standard ingestion harness.
    import logging
    from uuid import UUID
    from tests.test_frame_ingestion_api import start, png
    sid, _ = start(frame_client)
    with caplog.at_level(logging.DEBUG, logger="app.services.vision.ingestion"):
        ingestion.ingest(session_id=UUID(sid), image_bytes=png(), content_type="image/png", captured_at=fake_clock())
    records = [r.getMessage() for r in caplog.records if "vision_sharpness" in r.getMessage()]
    assert len(records) == 1 and all(key in records[0] for key in ("min=", "median=", "max="))


def test_sharpness_statistics_are_session_scoped(frame_client, ingestion, fake_clock, monotonic, caplog):
    import logging
    from uuid import UUID
    from tests.test_frame_ingestion_api import start, png
    first, _ = start(frame_client)
    second, _ = start(frame_client)
    values = iter([.1,.3,.9])
    ingestion._runtime.pipeline().quality_fn = lambda image: FrameQuality(.5,next(values),.8)
    with caplog.at_level(logging.DEBUG, logger="app.services.vision.ingestion"):
        for sid in [first, first, second]:
            ingestion.ingest(session_id=UUID(sid), image_bytes=png(), content_type="image/png", captured_at=fake_clock())
            fake_clock.advance(2)
            monotonic.t += 2
    records = [r.getMessage() for r in caplog.records if "vision_sharpness" in r.getMessage()]
    assert "min=0.1000 median=0.2000 max=0.3000 samples=2" in records[1]
    assert "min=0.9000 median=0.9000 max=0.9000 samples=1" in records[2]


from tests.test_frame_ingestion_api import detector, frame_client, ingestion, monotonic  # noqa: E402,F401
