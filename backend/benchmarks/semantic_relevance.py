"""Offline Phase 7F baseline/hybrid evaluation on manually reviewed public fixtures.

Run from repository root with the existing backend interpreter. No downloads;
--checkpoint must name existing weights. Labels/OCR are controlled annotations,
not detector/OCR performance measurements. Image embeddings are real OpenCLIP.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid5, NAMESPACE_URL

from PIL import Image

from app.schemas.evidence import AnalysisRun, BoundingBox, EvidenceProvenance, FrameEvidence, ObjectDetection, OcrLine
from app.schemas.sessions import ConsentRecord
from app.services.memory.semantic_search import search
from app.services.memory.visual_memory import InMemoryVisualMemory
from app.services.vision.decoder import frame_quality
from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider
from app.services.vision.embeddings.similarity import cosine_distance
from app.services.vision.embeddings.validation import format_pgvector
from app.services.vision.preprocessing import DecodedImage
from benchmarks.fixtures import retrieval_gallery

QUERIES = {
    "laptop": "laptop", "cup": "bottle_cup", "chair": "office", "book": "bookshelf",
    "keyboard": "laptop", "Something used for drinking": "bottle_cup", "Something to sit on": "office",
    "elephant": None, "ocean": None, "ROOM 204": "room_204",
}
# Manual contact-sheet review: the object scenes show chair/door, bottle/mug,
# laptop/keyboard; the renderer shows books on shelves. Dark/blur variants are
# degraded negatives for usable relevance. Blown-out bottle/cup loses detail.
OBJECTS = {"office": ["chair", "door"], "bottle_cup": ["bottle", "cup"],
           "laptop": ["laptop"], "bookshelf": ["book"]}  # keyboard deliberately absent
TEXT = {"room_204": "ROOM 204", "exit_sign": "EXIT", "arabic_exit": "مخرج الطوارئ"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--verify-postgres", action="store_true", help="Read-only cosine parity against configured local PostgreSQL")
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    torch.set_num_threads(1)
    embedder = OpenClipEmbeddingProvider(args.checkpoint)
    now = datetime.now(timezone.utc)
    sid = UUID(int=uuid5(NAMESPACE_URL, "viewsense-phase7f-evaluation").int, version=4)
    box = BoundingBox(x_min=0, y_min=0, x_max=1, y_max=1)
    root = Path(__file__).parent / "fixtures" / "real"
    spec = json.loads((root / "labels.json").read_text(encoding="utf-8"))["images"]
    sources = [(i["id"], i["group"], i["degradation"], (root/i["file"]).read_bytes()) for i in spec]
    bookshelf = next(i for i in retrieval_gallery() if i.id == "bookshelf")
    sources.append(("bookshelf", "bookshelf", "clean", bookshelf.data))
    frames, names, groups, quality = [], {}, {}, {}
    for name, group, degradation, data in sources:
        im = Image.open(io.BytesIO(data)).convert("RGB")
        q = frame_quality(DecodedImage(rgb=im.tobytes(), width=im.width, height=im.height))
        fid = UUID(int=uuid5(sid, name).int, version=4)
        names[fid] = name
        # Frozen manual judgments, independent of rank/scores/quality detector.
        groups[fid] = group if (degradation in {"clean", "rotated", "overexposed"}
            and name != "bottle_cup_overexposed") else None
        if group == "room_204":
            groups[fid] = group  # all five sign variants remain manually readable
        quality[name] = list(q.issues)
        frames.append(FrameEvidence(frame_id=fid, session_id=sid, captured_at=now,
            clip_embedding=embedder.embed_rgb(im.tobytes(), *im.size), quality_score=q.score,
            detections=[ObjectDetection(label=l, confidence=.9, bbox=box) for l in OBJECTS.get(group, [])],
            ocr_lines=[OcrLine(text=TEXT[group], confidence=.9, bbox=box)] if group in TEXT else [],
            provenance=EvidenceProvenance(pipeline_version="controlled-annotations/phase7f", processed_width=im.width,
                processed_height=im.height, quality_issues=list(q.issues),
                detection=AnalysisRun(provider="manual-fixture-labels", status="ok"),
                ocr=AnalysisRun(provider="manual-fixture-text", status="ok"),
                embedding=AnalysisRun(provider=embedder.name, model_version=embedder.model_version, status="ok"))))
    # Cache text vectors only for this evaluation, not private query text at runtime.
    vectors = {}
    original = embedder.embed_text
    def encode(text):
        if text not in vectors:
            vectors[text] = original(text)
        return vectors[text]
    embedder.embed_text = encode
    report = {"fixture_count": len(frames), "checkpoint_sha256": hashlib.file_digest(Path(args.checkpoint).open("rb"), "sha256").hexdigest(),
              "preprocessing": re.sub(r" at 0x[0-9A-Fa-f]+", "", str(embedder._preprocess)),
              "manual_usable_relevance": {names[k]:v for k,v in groups.items()},
              "quality_issues": quality, "queries": []}
    for without_labels in (False, True):
        memory = InMemoryVisualMemory()
        for f in frames:
            memory.record(f.model_copy(update={"detections": [], "ocr_lines": []}) if without_labels else f,
                consent=ConsentRecord(camera=True, policy_version="test", recorded_at=now), session_active=True,
                retention=timedelta(minutes=3), now=now)
        for text, target in QUERIES.items():
            baseline = memory.search_similar(sid, encode(text), limit=12)
            corrected = search(memory, embedder, sid, text, now=now, retention=timedelta(minutes=3), limit=12)
            row = {"query": text, "without_labels_or_ocr": without_labels}
            for label, ids in (("baseline", [h.frame_id for h in baseline]), ("corrected", [h.evidence.frame_id for h in corrected])):
                relevant = [bool(target and groups[i] == target) for i in ids]
                rr = next((1/(i+1) for i,v in enumerate(relevant) if v), 0.)
                row[label] = {"count": len(ids), "precision_at_3": sum(relevant[:3])/3,
                    "reciprocal_rank": rr, "returned_precision": sum(relevant)/len(ids) if ids else None,
                    "ranking": [names[i] for i in ids]}
                # Also retain object/text presence-only metrics: quality changes
                # must not be confused with improved object recognition.
                present = [bool(target and (names[i].startswith(target + "_") or names[i] == target)) for i in ids]
                row[label]["presence_precision_at_3"] = sum(present[:3])/3
                row[label]["presence_reciprocal_rank"] = next((1/(i+1) for i,v in enumerate(present) if v), 0.)
            report["queries"].append(row)
    for mode in (False, True):
        rows = [r for r in report["queries"] if r["without_labels_or_ocr"] == mode]
        for label in ("baseline", "corrected"):
            # Absent queries have RR/P@3=0 and are reported separately for emptiness.
            positive = [r for r in rows if QUERIES[r["query"]]]
            print("without_labels", mode, label, "P@3", round(sum(r[label]["precision_at_3"] for r in positive)/len(positive),4),
                  "MRR", round(sum(r[label]["reciprocal_rank"] for r in positive)/len(positive),4))
        for r in rows:
            print(r["query"], r["baseline"], "=>", r["corrected"])
    norms = lambda vs: [sum(x*x for x in v)**.5 for v in vs]
    report["embedding_validation"] = {"dimensions": len(frames[0].clip_embedding),
        "image_norm_range": [min(norms(f.clip_embedding for f in frames)), max(norms(f.clip_embedding for f in frames))],
        "text_norm_range": [min(norms(vectors.values())), max(norms(vectors.values()))]}
    if args.verify_postgres:
        import psycopg
        from urllib.parse import urlsplit
        from app.config import Settings
        url = Settings().database_url
        if urlsplit(url).hostname not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("Cosine parity requires configured local PostgreSQL")
        errors = []
        with psycopg.connect(url, connect_timeout=5) as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            for text in ("laptop", "cup", "chair", "book", "keyboard"):
                a, b = encode(text), frames[0].clip_embedding
                distance = float(conn.execute("SELECT %s::vector <=> %s::vector", (format_pgvector(a), format_pgvector(b))).fetchone()[0])
                errors.append(abs(distance - cosine_distance(a, b)))
        report["embedding_validation"]["postgres_cosine_max_error"] = max(errors)
    Path(args.output).write_text(json.dumps(report, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
