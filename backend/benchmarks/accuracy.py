"""Answer accuracy over the golden set, through ``QuestionService`` (same path as POST /questions)."""

from __future__ import annotations

import time
from datetime import timedelta
from uuid import uuid4

from app.core.datetime_utils import utc_now
from app.schemas.questions import QuestionCreate
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.questions.question_service import QuestionService
from app.services.storage.memory_store import MemoryStore
from benchmarks.fixtures import benchmark_consent, golden_frame_evidence, load_json
from benchmarks.metrics import summarize_latencies
from benchmarks.providers import ProviderSet, RecordingVlm, Stage
from benchmarks.scoring import Expectation, score_answer, summarize_verdicts


def run_accuracy_for(stage: Stage, providers: ProviderSet) -> dict:
    if not stage.available:
        return {"provider": stage.name, "status": "NOT RUN", "reason": stage.reason}

    golden = load_json("golden_qa.json")
    vlm = RecordingVlm(stage.provider)
    store = MemoryStore(max_frames_per_session=1000)
    memory = InMemoryVisualMemory(max_frames_per_session=1000)
    items: list[dict] = []
    question_ms: list[float] = []

    for item in golden["items"]:
        expected = Expectation.from_dict(item["expected"])
        now = utc_now()
        session_id, other_session = uuid4(), uuid4()
        consent = benchmark_consent(now)
        for frame in item["frames"]:
            target = other_session if frame.get("session") == "other" else session_id
            evidence = golden_frame_evidence(frame, session_id=target, now=now)
            store.add_frame(evidence)
            memory.record(
                evidence, consent=consent, session_active=True,
                retention=timedelta(hours=1), now=now,
            )
        service = QuestionService(
            store=store, vlm=vlm, settings=providers.settings,
            visual_memory=memory, clock=lambda now=now: now,
        )
        calls_before = len(vlm.calls)
        started = time.perf_counter()
        error = None
        try:
            response = service.answer_question(
                QuestionCreate(
                    session_id=session_id, question_text=item["question"],
                    language=golden.get("language", "en"),
                )
            )
        except Exception as exc:  # noqa: BLE001 - a failing provider is a result, not a crash
            response, error = None, type(exc).__name__
        question_ms.append((time.perf_counter() - started) * 1000.0)
        call = vlm.calls[-1] if len(vlm.calls) > calls_before else None

        if response is None:
            items.append({
                "id": item["id"], "question": item["question"],
                "expected_type": expected.type, "verdict": "wrong",
                "error": error,
            })
            continue
        verdict = score_answer(expected, response.answer_text, response.uncertainty.level)
        items.append({
            "id": item["id"],
            "question": item["question"],
            "expected_type": expected.type,
            "verdict": verdict.verdict,
            "answer_text": response.answer_text,
            "uncertainty": response.uncertainty.level,
            "forbidden_hits": list(verdict.forbidden_hits),
            "vlm_used_fallback": call.used_fallback if call else None,
            "vlm_error": call.error if call else None,
            "vlm_latency_ms": round(call.latency_ms, 2) if call else None,
        })

    summary = summarize_verdicts([i["verdict"] for i in items])
    fallbacks = sum(1 for c in vlm.calls if c.used_fallback)
    if vlm.calls and fallbacks == len(vlm.calls) and stage.name not in ("mock", "grounded"):
        # The model never answered: scoring template fallbacks as model output would be dishonest.
        errors = sorted({c.error for c in vlm.calls if c.error})
        return {
            "provider": stage.name,
            "model_version": stage.model_version,
            "status": "NOT RUN",
            "reason": "every VLM call failed or fell back to evidence templates"
            + (f" ({', '.join(errors)})" if errors else ""),
            "vlm_fallbacks": fallbacks,
            "items": items,
        }
    warning = (
        f"{fallbacks}/{len(vlm.calls)} answers came from template fallback, not the model"
        if fallbacks else None
    )
    return {
        "warning": warning,
        "provider": stage.name,
        "model_version": stage.model_version,
        "status": "RUN",
        "note": stage.note,
        "summary": summary,
        "vlm_fallbacks": fallbacks,
        "vlm_latency": summarize_latencies([c.latency_ms for c in vlm.calls]) if vlm.calls else None,
        "question_latency": summarize_latencies(question_ms) if question_ms else None,
        "items": items,
    }
