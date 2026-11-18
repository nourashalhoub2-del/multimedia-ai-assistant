"""Search quality: image-anchored semantic retrieval (recall@1 / recall@5 / MRR).

Mirrors the production path: a frame embedding is stored with the observation
and ``VisualMemory.search_similar`` ranks the session's observations by cosine
distance to an anchor embedding. Each query is a perturbed copy of one gallery
image; that gallery observation is the single relevant result.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from uuid import uuid4

from app.core.datetime_utils import utc_now
from app.schemas.evidence import AnalysisRun, EvidenceProvenance, FrameEvidence
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.vision.decoder import PillowDecoder
from app.services.vision.image_validation import validate_image
from app.services.vision.preprocessing import plan_preprocessing
from benchmarks.fixtures import benchmark_consent, perturb, perturbations, retrieval_gallery
from benchmarks.metrics import mean_reciprocal_rank, recall_at_k
from benchmarks.providers import Stage

_SEARCH_LIMIT = 10


def _embed(embedder, decoder: PillowDecoder, data: bytes) -> tuple[list[float], int, int]:
    plan = plan_preprocessing(validate_image(data), max_side=1280)
    decoded = decoder.decode(data, plan)
    return embedder.embed_rgb(decoded.rgb, decoded.width, decoded.height), decoded.width, decoded.height


def run_retrieval(stage: Stage) -> dict:
    if not stage.available:
        return {"status": "NOT RUN", "reason": stage.reason, "embedder": stage.name}

    embedder = stage.provider
    decoder = PillowDecoder()
    memory = InMemoryVisualMemory(max_frames_per_session=10_000)
    session_id = uuid4()
    now = utc_now()
    consent = benchmark_consent(now)
    gallery = retrieval_gallery()
    frame_of: dict[str, object] = {}

    for i, item in enumerate(gallery):
        vector, width, height = _embed(embedder, decoder, item.data)
        frame_id = uuid4()
        frame_of[item.id] = frame_id
        evidence = FrameEvidence(
            frame_id=frame_id,
            session_id=session_id,
            captured_at=now - timedelta(seconds=len(gallery) - i),
            clip_embedding=vector,
            clip_embedding_id=str(frame_id),
            provenance=EvidenceProvenance(
                pipeline_version="benchmark-retrieval/1",
                processed_width=width,
                processed_height=height,
                detection=AnalysisRun(provider="none", status="unavailable"),
                ocr=AnalysisRun(provider="none", status="unavailable"),
                embedding=AnalysisRun(provider=embedder.name, model_version=stage.model_version, status="ok"),
            ),
        )
        memory.record(evidence, consent=consent, session_active=True, retention=timedelta(hours=1), now=now)

    rankings: list[list] = []
    relevant: list[set] = []
    per_kind: dict[str, tuple[list, list]] = defaultdict(lambda: ([], []))
    for item in gallery:
        for kind in perturbations():
            vector, _, _ = _embed(embedder, decoder, perturb(item.data, kind))
            hits = memory.search_similar(session_id, vector, limit=_SEARCH_LIMIT)
            ranked = [h.frame_id for h in hits]
            rel = {frame_of[item.id]}
            rankings.append(ranked)
            relevant.append(rel)
            per_kind[kind][0].append(ranked)
            per_kind[kind][1].append(rel)

    return {
        "status": "RUN",
        "embedder": stage.name,
        "model_version": stage.model_version,
        "note": stage.note,
        "gallery_size": len(gallery),
        "queries": len(rankings),
        "recall_at_1": round(recall_at_k(rankings, relevant, 1), 4),
        "recall_at_5": round(recall_at_k(rankings, relevant, 5), 4),
        "mrr": round(mean_reciprocal_rank(rankings, relevant), 4),
        "recall_at_1_by_perturbation": {
            kind: round(recall_at_k(r, rel, 1), 4) for kind, (r, rel) in per_kind.items()
        },
        "gallery_sources": sorted({g.source for g in gallery}),
    }


def run_time_retrieval() -> dict:
    """Time/label retrieval through the production question router (no models needed).

    Each question is planned by ``plan_question_retrieval`` (Task 46) and executed with
    ``VisualMemory.query``. Relevant = observations with the asked label inside the
    question's time window. ``expect_empty`` queries must return no matching observation.
    """
    from app.schemas.evidence import BoundingBox, ObjectDetection
    from app.services.questions.retrieval_router import plan_question_retrieval
    from benchmarks.fixtures import load_json

    spec = load_json("time_retrieval.json")
    memory = InMemoryVisualMemory(max_frames_per_session=10_000)
    session_id = uuid4()
    now = utc_now()
    consent = benchmark_consent(now)
    box = BoundingBox(x_min=0.2, y_min=0.2, x_max=0.8, y_max=0.8)
    frame_of: dict[str, object] = {}
    vocabulary: set[str] = set()
    for obs in spec["timeline"]:
        frame_id = uuid4()
        frame_of[obs["id"]] = frame_id
        vocabulary.update(obs["detections"])
        memory.record(
            FrameEvidence(
                frame_id=frame_id,
                session_id=session_id,
                captured_at=now - timedelta(minutes=obs["minutes_ago"]),
                detections=[ObjectDetection(label=lbl, confidence=0.9, bbox=box) for lbl in obs["detections"]],
                provenance=EvidenceProvenance(
                    pipeline_version="benchmark-time/1",
                    processed_width=640,
                    processed_height=480,
                    detection=AnalysisRun(provider="timeline-fixture", status="ok"),
                    ocr=AnalysisRun(provider="none", status="unavailable"),
                ),
            ),
            consent=consent, session_active=True, retention=timedelta(days=1), now=now,
        )

    rankings, relevant, details = [], [], []
    empty_total = empty_correct = 0
    for q in spec["queries"]:
        plan = plan_question_retrieval(
            q["question"], detection_vocabulary=frozenset(vocabulary), now=now, retrieval_limit=10,
        )
        ranked = []
        if plan.run_visual_memory_query and plan.observation_query is not None:
            ranked = [e.frame_id for e in memory.query(session_id, plan.observation_query).observations]
        detail = {
            "id": q["id"], "question": q["question"], "routed_intent": plan.routed_intent,
            "target_label": plan.target_label, "returned": len(ranked),
        }
        if q.get("expect_empty"):
            empty_total += 1
            detail["correct_empty"] = not ranked
            empty_correct += int(not ranked)
        else:
            rel = {frame_of[r] for r in q["relevant"]}
            rankings.append(ranked)
            relevant.append(rel)
            detail["hit_at_1"] = bool(ranked[:1]) and ranked[0] in rel
            detail["all_relevant_returned"] = rel <= set(ranked)
        details.append(detail)

    return {
        "status": "RUN",
        "timeline_size": len(spec["timeline"]),
        "queries": len(spec["queries"]),
        "recall_at_1": round(recall_at_k(rankings, relevant, 1), 4),
        "recall_at_5": round(recall_at_k(rankings, relevant, 5), 4),
        "mrr": round(mean_reciprocal_rank(rankings, relevant), 4),
        "full_recall_rate": round(sum(d.get("all_relevant_returned", False) for d in details) / len(rankings), 4),
        "empty_correct": f"{empty_correct}/{empty_total}",
        "items": details,
    }
