"""Per-stage latency (p50/p95) and peak RSS.

Vision stages are timed by the production ``VisionPipeline.process_frame``
(its own ``timings_ms``). DB write / retrieval time the configured
``VisualMemory`` backend. The VLM stage timing comes from the accuracy run
(one call per golden question) so slow real models are not run twice.
"""

from __future__ import annotations

import io
import time
from datetime import timedelta
from uuid import uuid4

from app.core.datetime_utils import utc_now
from app.services.speech.audio import validate_wav
from app.services.speech.providers import normalize_for_tts
from app.services.vision.image_validation import validate_image
from app.services.vision.preprocessing import plan_preprocessing
from PIL import Image

from benchmarks.fixtures import benchmark_consent, golden_frame_evidence, speed_images, synthetic_wav
from benchmarks.metrics import summarize_latencies
from benchmarks.providers import ProviderSet, ThumbnailEmbedder
from benchmarks.sysinfo import peak_rss_bytes, to_mb

_TTS_TEXT = "The sign appears to say EXIT, based on recent camera evidence."


def _row(stage: str, provider: str, samples: list[float] | None, *, reason: str | None = None, note: str | None = None) -> dict:
    row = {"stage": stage, "provider": provider, "note": note}
    if samples:
        row.update(status="RUN", **summarize_latencies(samples))
    else:
        row.update(status="NOT RUN", reason=reason or "no samples")
    row["peak_rss_mb_after"] = to_mb(peak_rss_bytes())
    return row


def _timed(fn, *args, **kwargs) -> tuple[float, object]:
    started = time.perf_counter()
    result = fn(*args, **kwargs)
    return (time.perf_counter() - started) * 1000.0, result


def run_speed(providers: ProviderSet, iterations: int) -> tuple[list[dict], list]:
    """Return (rows, evidences produced by the vision pipeline)."""
    rows: list[dict] = []
    images = speed_images()
    samples: dict[str, list[float]] = {"decode": [], "detection": [], "ocr": [], "embedding": []}
    evidences = []
    pipeline = providers.vision_pipeline
    now = utc_now()
    consent = benchmark_consent(now)
    session_id = uuid4()

    if pipeline is None:
        rows.append(_row("decode_preprocess", "pillow", None, reason="Pillow decoder unavailable"))
    else:
        for _ in range(iterations):
            for data in images:
                result = pipeline.process_frame(
                    session_id=session_id, consent=consent, session_active=True,
                    captured_at=utc_now(), image_bytes=data, declared_mime="image/png",
                )
                if "decode" in result.timings_ms:
                    samples["decode"].append(result.timings_ms["decode"])
                prov = result.evidence.provenance if result.evidence else None
                for step in ("detection", "ocr", "embedding"):
                    run = getattr(prov, step, None) if prov else None
                    if run is not None and run.status == "ok" and run.latency_ms is not None:
                        samples[step].append(run.latency_ms)
                if result.evidence is not None:
                    evidences.append(result.evidence)
        rows.append(_row("decode_preprocess", "pillow", samples["decode"], note="validate + EXIF + resize + RGB"))
        rows.append(_quality_row(pipeline, images, iterations))

    for stage in (providers.detector, providers.ocr, providers.embedding):
        rows.append(_row(
            stage.key, stage.name, samples[stage.key] if stage.available else None,
            reason=stage.reason or "provider did not return ok", note=stage.note,
        ))

    rows.extend(_storage_rows(providers, evidences, session_id, consent))
    rows.extend(_speech_rows(providers, iterations))
    return rows, evidences


def _quality_row(pipeline, images: list[bytes], iterations: int) -> dict:
    """Frame quality check (brightness / blur) timed on already-decoded frames."""
    if pipeline.quality_fn is None:
        return _row("quality_check", "frame_quality", None, reason="quality function not configured")
    decoded = []
    for data in images:
        plan = plan_preprocessing(validate_image(data), max_side=pipeline.max_side)
        decoded.append(pipeline.decoder.decode(data, plan))
    samples = []
    for _ in range(iterations):
        for frame in decoded:
            ms, _ = _timed(pipeline.quality_fn, frame)
            samples.append(ms)
    return _row("quality_check", "frame_quality", samples, note="brightness/exposure/blur metrics")


def _storage_rows(providers: ProviderSet, evidences: list, session_id, consent) -> list[dict]:
    note = providers.memory_backend
    if not evidences:
        # No model produced evidence: time storage with synthetic thumbnail-embedded evidence,
        # because DB write / retrieval cost does not depend on which model produced it.
        embedder = ThumbnailEmbedder()
        for i, data in enumerate(speed_images()):
            img = Image.open(io.BytesIO(data)).convert("RGB")
            ev = golden_frame_evidence({"offset_s": i, "detections": [["chair", 0.9]]}, session_id=session_id, now=utc_now())
            evidences.append(ev.model_copy(update={
                "clip_embedding": embedder.embed_rgb(img.tobytes(), *img.size),
                "clip_embedding_id": str(ev.frame_id),
            }))
        note += "; synthetic evidence (no vision provider produced any)"
    try:
        memory, close = providers.memory_factory()
    except Exception as exc:  # noqa: BLE001
        reason = f"backend unavailable: {type(exc).__name__}"
        return [_row("db_write", providers.memory_backend, None, reason=reason),
                _row("retrieval", providers.memory_backend, None, reason=reason)]

    write_ms: list[float] = []
    search_ms: list[float] = []
    try:
        now = utc_now()
        for ev in evidences:
            ms, _ = _timed(memory.record, ev, consent=consent, session_active=True,
                           retention=timedelta(hours=1), now=now)
            write_ms.append(ms)
        anchors = [ev.clip_embedding for ev in evidences if ev.clip_embedding][:20]
        for vec in anchors:
            ms, _ = _timed(memory.search_similar, session_id, vec, limit=5)
            search_ms.append(ms)
    except Exception as exc:  # noqa: BLE001
        reason = f"backend error: {type(exc).__name__}"
        return [_row("db_write", providers.memory_backend, write_ms or None, reason=reason),
                _row("retrieval", providers.memory_backend, search_ms or None, reason=reason)]
    finally:
        try:
            memory.delete_session(session_id)
        finally:
            close()
    stored = len(evidences)
    return [
        _row("db_write", providers.memory_backend, write_ms, note=note),
        _row("retrieval", providers.memory_backend, search_ms,
             reason="no stored embeddings", note=f"{note}; cosine top-5 over {stored} observations"),
    ]


def _speech_rows(providers: ProviderSet, iterations: int) -> list[dict]:
    rows = []
    stt, tts = providers.stt, providers.tts
    if stt.available:
        wav = synthetic_wav()
        stt_ms = []
        error = None
        for _ in range(iterations):
            started = time.perf_counter()
            try:
                stt.provider.transcribe(validate_wav(wav), "en")
            except Exception as exc:  # noqa: BLE001 - empty/unintelligible is still a timed call
                error = type(exc).__name__
            stt_ms.append((time.perf_counter() - started) * 1000.0)
        note = "3 s synthetic non-speech 16 kHz WAV; latency only, no WER"
        if error:
            note += f"; provider raised {error}"
        rows.append(_row("stt", stt.name, stt_ms, note=(stt.note + "; " if stt.note else "") + note))
    else:
        rows.append(_row("stt", stt.name, None, reason=stt.reason))

    if tts.available:
        text = normalize_for_tts(_TTS_TEXT, max_chars=600)
        tts_ms = []
        failed = None
        for _ in range(iterations):
            try:
                ms, _ = _timed(tts.provider.synthesize, text, "en", rate=1.0)
                tts_ms.append(ms)
            except Exception as exc:  # noqa: BLE001
                failed = type(exc).__name__
        rows.append(_row("tts", tts.name, tts_ms or None,
                         reason=f"provider raised {failed}" if failed else None,
                         note=(tts.note or "") + f" {len(text)}-char answer sentence"))
    else:
        rows.append(_row("tts", tts.name, None, reason=tts.reason))
    return rows
