from __future__ import annotations

from pathlib import Path

import pytest

from app.services.speech.stt_metrics import append_stt_wer_log, word_error_rate


def test_word_error_rate() -> None:
    assert word_error_rate(reference="hello world", hypothesis="hello world") == 0.0
    assert word_error_rate(reference="one two three", hypothesis="one four three") == pytest.approx(1 / 3)
    assert word_error_rate(reference="", hypothesis="x") == 1.0


def test_append_stt_wer_log_writes_jsonl(tmp_path: Path) -> None:
    log = tmp_path / "stt-wer.jsonl"
    wer = append_stt_wer_log(
        log,
        model_size="tiny",
        language="ar",
        reference="مخرج",
        hypothesis="مخرج الطوارئ",
        audio_seconds=1.5,
    )
    assert wer > 0
    line = log.read_text(encoding="utf-8").strip()
    assert '"model_size": "tiny"' in line
    assert '"language": "ar"' in line
    assert "مخرج" not in line  # no raw transcript text in log payload by policy — refs only counts
    assert '"ref_word_count"' in line
