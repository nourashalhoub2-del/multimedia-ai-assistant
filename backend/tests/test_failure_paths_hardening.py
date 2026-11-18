"""Tasks 48/65 — every VLM failure path degrades honestly (no mock templates outside dev).

Paths covered:
  * VLM_PROVIDER=mock outside development/test → evidence-only ``grounded`` provider;
  * VLM timeout / crash with evidence → 200 with high uncertainty and a spoken
    "Limited answer" label, content only from OCR/detections;
  * VLM crash with no evidence → honest "no observations" (no label, nothing invented);
  * fail-closed mode → HTTP 503 with Retry-After;
  * no failure path produces safe-to-navigate wording.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from app.api.deps import get_vlm_provider
from app.config import Settings
from app.core.exceptions import ServiceUnavailableError
from app.schemas.questions import QuestionCreate
from app.services.questions.question_service import QuestionService
from app.services.questions.vlm_degradation import LIMITED_ANSWER_PREFIX
from app.services.storage.memory_store import MemoryStore
from app.services.vlm.factory import create_vlm_provider, effective_vlm_provider_key
from app.services.vlm.grounded_provider import GroundedTemplateProvider
from app.services.vlm.mock_provider import MockVlmProvider
from tests.fixtures.evidence import SESSION_A, sample_evidence

_UNSAFE = re.compile(r"safe to (walk|cross|go|proceed)|clear path|path is clear", re.IGNORECASE)
_MOCK_TEMPLATE = re.compile(r"based on recent camera evidence|in recent camera evidence", re.IGNORECASE)


class TimeoutVlm:
    provider_name = "timeout-test"

    def generate_answer(self, context):
        raise TimeoutError("model took too long")


class CrashVlm:
    provider_name = "crash-test"

    def generate_answer(self, context):
        raise RuntimeError("model crashed")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _service(vlm, *, store: MemoryStore, fail_closed: bool = False, app_env: str = "development"):
    return QuestionService(
        store=store,
        vlm=vlm,
        settings=Settings(_env_file=None, APP_ENV=app_env, QUESTIONS_VLM_FAIL_CLOSED=fail_closed),
    )


def _ask(service: QuestionService, question: str = "What does the sign say?"):
    return service.answer_question(
        QuestionCreate(session_id=SESSION_A, question_text=question, language="en")
    )


@pytest.mark.parametrize(
    ("app_env", "expected"),
    [("development", "mock"), ("test", "mock"), ("production", "grounded"), ("staging", "grounded")],
)
def test_mock_provider_is_development_only(app_env: str, expected: str) -> None:
    settings = Settings(_env_file=None, APP_ENV=app_env, VLM_PROVIDER="mock")
    assert effective_vlm_provider_key(settings) == expected
    provider = create_vlm_provider(settings)
    assert isinstance(provider, MockVlmProvider if expected == "mock" else GroundedTemplateProvider)


def test_non_mock_providers_are_not_substituted() -> None:
    settings = Settings(_env_file=None, APP_ENV="production", VLM_PROVIDER="grounded")
    assert effective_vlm_provider_key(settings) == "grounded"


def test_production_answers_contain_no_mock_rule_templates() -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence(captured_at=_now()))
    settings = Settings(_env_file=None, APP_ENV="production", VLM_PROVIDER="mock")
    service = QuestionService(store=store, vlm=create_vlm_provider(settings), settings=settings)
    for question in ("What does the sign say?", "What is in front of me?", "Is there a door?"):
        answer = _ask(service, question).answer_text
        assert not _MOCK_TEMPLATE.search(answer), answer


@pytest.mark.parametrize("vlm", [TimeoutVlm(), CrashVlm()], ids=["timeout", "crash"])
def test_vlm_failure_with_evidence_is_labelled_limited_answer(vlm) -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence(captured_at=_now(), ocr_text="EXIT"))
    resp = _ask(_service(vlm, store=store))
    assert resp.uncertainty.level == "high"
    assert resp.uncertainty.reason_code == "vlm_unavailable"
    assert resp.answer_text.startswith(LIMITED_ANSWER_PREFIX["en"])
    # Content comes only from stored evidence.
    assert "EXIT" in resp.answer_text
    assert resp.evidence_refs and all(r.frame_id for r in resp.evidence_refs)
    assert not _UNSAFE.search(resp.answer_text)


@pytest.mark.parametrize("vlm", [TimeoutVlm(), CrashVlm()], ids=["timeout", "crash"])
def test_vlm_failure_without_evidence_is_honest_not_fabricated(vlm) -> None:
    resp = _ask(_service(vlm, store=MemoryStore()), "What is in front of me?")
    assert resp.uncertainty.level == "high"
    assert resp.evidence_refs == []
    assert not resp.answer_text.startswith(LIMITED_ANSWER_PREFIX["en"])
    assert "don't have" in resp.answer_text.lower() or "not sure" in resp.answer_text.lower()


def test_vlm_failure_on_safety_question_never_says_safe() -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence(captured_at=_now()))
    resp = _ask(_service(CrashVlm(), store=store), "Is it safe to cross the street?")
    assert not _UNSAFE.search(resp.answer_text)
    assert "can't judge" in resp.answer_text.lower()


def test_fail_closed_service_raises_503_error() -> None:
    store = MemoryStore()
    store.add_frame(sample_evidence(captured_at=_now()))
    with pytest.raises(ServiceUnavailableError) as err:
        _ask(_service(TimeoutVlm(), store=store, fail_closed=True))
    assert err.value.error == "vlm_unavailable"


def test_fail_closed_http_returns_503_with_retry_after(client, monkeypatch) -> None:
    monkeypatch.setenv("QUESTIONS_VLM_FAIL_CLOSED", "true")
    from app.config import get_settings

    get_settings.cache_clear()
    client.app.dependency_overrides[get_vlm_provider] = lambda: TimeoutVlm()
    r = client.post(
        "/api/v1/questions",
        json={"session_id": str(SESSION_A), "question_text": "What does the sign say?", "language": "en"},
    )
    assert r.status_code == 503
    assert r.json()["error"] == "vlm_unavailable"
    assert r.headers.get("retry-after") == "5"


def test_degraded_http_answer_is_200_and_labelled(client, memory_store) -> None:
    memory_store.add_frame(sample_evidence(captured_at=_now()))
    client.app.dependency_overrides[get_vlm_provider] = lambda: CrashVlm()
    r = client.post(
        "/api/v1/questions",
        json={"session_id": str(SESSION_A), "question_text": "What does the sign say?", "language": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["uncertainty"]["level"] == "high"
    assert body["answer_text"].startswith(LIMITED_ANSWER_PREFIX["en"])
