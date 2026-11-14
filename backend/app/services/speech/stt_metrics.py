"""STT evaluation helpers (Task 33). WER logging for EN/AR benchmarks — no inference."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def word_error_rate(*, reference: str, hypothesis: str) -> float:
    """WER = word edits / max(word count in reference, 1)."""
    ref_words = reference.strip().split()
    hyp_words = hypothesis.strip().split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    # Word-level Levenshtein.
    prev = list(range(len(hyp_words) + 1))
    for i, rw in enumerate(ref_words, start=1):
        cur = [i]
        for j, hw in enumerate(hyp_words, start=1):
            ins = cur[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (0 if rw == hw else 1)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1] / len(ref_words)


def append_stt_wer_log(
    path: str | Path,
    *,
    model_size: str,
    language: str,
    reference: str,
    hypothesis: str,
    audio_seconds: float | None = None,
    device: str = "cpu",
) -> float:
    """Append one JSON line with WER; returns computed WER. Does not log raw audio."""
    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    wer = word_error_rate(reference=reference, hypothesis=hypothesis)
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "model_size": model_size,
        "language": language,
        "device": device,
        "wer": round(wer, 6),
        "ref_word_count": len(reference.split()),
        "hyp_word_count": len(hypothesis.split()),
        "audio_seconds": audio_seconds,
    }
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    return wer
