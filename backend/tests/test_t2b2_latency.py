"""Targeted CPU critical-path checks; synthetic inputs only."""
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest

from app.config import Settings
from app.schemas.questions import QuestionCreate
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.questions.question_service import QuestionService
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.smol_vlm_provider import SmolVlmProvider
from tests.test_livekit_frame_sampler import _live, _p, detector, sampler_stack  # noqa: F401


@pytest.mark.parametrize(("provider", "text"), [
    ("grounded", "What is in front of me?"),
    ("grounded", "What do you see in front of me?"),
    ("grounded", "Is there a door?"),
    ("local_smol", "Is there a door?"),
])
def test_simple_completed_detection_does_not_call_vlm(sampler_stack, memory_store, provider, text):
    sampler, _, _, registry, clock = sampler_stack
    sid, _, _ = _live(registry); packet = _p(clock)
    sampler._ingestion.ingest(session_id=sid, image_bytes=packet.image_bytes,
        content_type=packet.content_type, captured_at=packet.captured_at)
    class ExpensiveModel:
        def generate_answer(self, _):
            pytest.fail("Simple grounded detection must not wait for generation")
    service = QuestionService(store=memory_store, vlm=ExpensiveModel(), clock=clock,
                              settings=Settings(_env_file=None, VLM_PROVIDER=provider))
    answer = service.answer_question(QuestionCreate(session_id=sid, question_text=text, language="en"))
    assert "door" in answer.answer_text.lower()


def test_do_not_start_generation_without_freshness_headroom(fake_clock):
    from tests.fixtures.evidence import sample_pipeline_evidence
    frame = sample_pipeline_evidence(captured_at=fake_clock()-timedelta(seconds=9))
    provider = SmolVlmProvider(Path("unused"), clock=fake_clock,
                               inferencer=lambda *_args, **_kwargs: pytest.fail("Evidence will expire"))
    answer = provider.generate_answer(QuestionContext(session_id=frame.session_id,
        question_text="Describe this scene", language="en", evidence_frames=[EvidenceFrame.from_frame_evidence(frame)]))
    assert answer.uncertainty.reason_code == "vlm_unavailable"


def test_timed_out_native_inference_retains_gate_until_completion():
    from app.services.inference_gate import InferenceGate, InferenceBusy
    from app.services.vision.pipeline import InferenceExecutor, StepTimeout
    gate = InferenceGate(); executor = InferenceExecutor(max_workers=1)
    entered, release = threading.Event(), threading.Event()
    def native_call():
        with gate.hold("native"):
            entered.set(); assert release.wait(2)
    try:
        with pytest.raises(StepTimeout):
            executor.run(native_call, timeout=.05)
        assert entered.is_set()
        with pytest.raises(InferenceBusy):
            with gate.hold("other", blocking=False):
                pass
    finally:
        release.set()
        executor._pool.shutdown(wait=True)
    with gate.hold("recovered", blocking=False):
        pass
