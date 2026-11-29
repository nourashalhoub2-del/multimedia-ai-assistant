"""Bounded hybrid search, with per-image contrastive evidence rather than a cutoff.

Lexical corroboration orders results before visual-only matches. A visual-only
match must describe the image better than generic room/object/text/empty prompts.
This is a conservative relevance heuristic, not a calibrated probability.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from app.schemas.evidence import FrameEvidence
from app.services.memory.query import ObservationQuery
from app.services.vision.embeddings.similarity import cosine_distance

BACKGROUND_PROMPTS = (
    "a photo of a room", "a photo of an object", "a photo of text", "a photo of nothing",
)
_STOP = frozenset("a an the something anything used for to on of in find show me frames with and is there".split())
_AFFORDANCES = (
    (re.compile(r"\b(?:drink|drinking)\b", re.I), ("cup", "mug", "bottle", "glass")),
    (re.compile(r"\b(?:sit on|sitting|seating)\b", re.I), ("chair", "bench", "couch", "sofa", "stool")),
)


def terms(text: str) -> tuple[str, ...]:
    return tuple(dict.fromkeys(w for w in re.findall(r"\w+", text.casefold()) if w not in _STOP))


def search_terms(text: str) -> tuple[str, ...]:
    words = list(terms(text))
    for pattern, labels in _AFFORDANCES:
        if pattern.search(text):
            words.extend(labels)
    return tuple(dict.fromkeys(words))[:10]


def usable(frame: FrameEvidence) -> bool:
    issues = set(frame.provenance.quality_issues if frame.provenance else ())
    return not (issues & {"image_too_dark", "image_overexposed"} or
                "image_blurry" in issues and "image_mild_blur" not in issues)


@dataclass(frozen=True)
class SemanticFrameHit:
    evidence: FrameEvidence
    similarity: float  # positive cosine, not a probability or a percentage confidence


def search(memory, embedder, session_id: UUID, text: str, *, now: datetime,
           retention: timedelta, limit: int) -> list[SemanticFrameHit]:
    query_terms = search_terms(text)
    vector = embedder.embed_text(text)
    # Pool is independent of the display limit: weak nearest neighbours cannot
    # crowd corroborated observations out before hybrid ranking.
    hits = memory.search_similar(session_id, vector, limit=100, since=now-retention)
    candidates = {f.frame_id: f for f in memory.fetch_observations(session_id, [h.frame_id for h in hits])}
    for query in (
        ObservationQuery(labels=tuple(t for t in query_terms if len(t) <= 64), since=now-retention, limit=100) if query_terms else None,
        ObservationQuery(text=" ".join(terms(text))[:100], since=now-retention, limit=100) if terms(text) else None,
    ):
        if query:
            candidates.update((f.frame_id, f) for f in memory.query(session_id, query).observations)
    backgrounds = [embedder.embed_text(p) for p in BACKGROUND_PROMPTS]
    # Standard CLIP photo prompt helps short nouns without replacing the user's
    # original semantic query. Affordance expansions corroborate stored labels.
    photo_vector = embedder.embed_text(f"a photo of {text}")
    ranked = []
    for frame in candidates.values():
        if (frame.session_id != session_id or not usable(frame)
                or not now-retention < frame.captured_at <= now):
            continue
        p = frame.provenance
        label_match = bool(p and p.detection.status == "ok" and any(
            set(terms(d.label)) and set(terms(d.label)) <= set(query_terms) for d in frame.detections))
        requested = set(terms(text))
        ocr_match = bool(p and p.ocr.status == "ok" and requested and any(
            requested <= set(terms(line.text)) for line in frame.ocr_lines))
        # CLIP's notion of 'room' cannot establish a specific room number.
        if any(word.isdecimal() for word in requested) and not ocr_match:
            continue
        corroborated = label_match or ocr_match
        cosine = 0.0
        visual_match = False
        emb = p.embedding if p else None
        # Never compare vectors from different providers/checkpoints.
        compatible = (emb and emb.status == "ok" and emb.provider == embedder.name
                      and emb.model_version == embedder.model_version)
        if frame.clip_embedding is not None and compatible:
            cosine = 1.0 - cosine_distance(vector, frame.clip_embedding)
            # Compare identically templated text. Mixing bare nouns with photo
            # prompts lets the high bare-word 'book' score on signs pass the gate.
            visual = 1.0-cosine_distance(photo_vector, frame.clip_embedding)
            background = max(1.0-cosine_distance(v, frame.clip_embedding) for v in backgrounds)
            visual_match = visual > background
        elif not corroborated:
            continue
        if corroborated or visual_match:
            ranked.append((corroborated, cosine, str(frame.frame_id), frame))
    ranked.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return [SemanticFrameHit(frame, max(0.0, min(1.0, cosine)))
            for _, cosine, _, frame in ranked[:max(1, min(limit, 20))]]
