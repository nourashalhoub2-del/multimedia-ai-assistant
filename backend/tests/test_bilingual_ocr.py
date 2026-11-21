"""English + Arabic OCR merge (BilingualOcrEngine)."""

from __future__ import annotations

from app.services.vision.adapters import BilingualOcrEngine, merge_bilingual_ocr, parse_paddle_output
from app.services.vision.providers import RawOcrLine


def _line(text: str, conf: float, box=(0, 0, 100, 20), lang: str = "en") -> RawOcrLine:
    return RawOcrLine(text, conf, box, False, lang)


def test_arabic_reading_replaces_latin_garbage_for_the_same_box() -> None:
    merged = merge_bilingual_ocr([_line("lal ws", 0.7)], [_line("انا مهندس", 0.6, lang="ar")])
    assert [(m.text, m.language) for m in merged] == [("انا مهندس", "ar")]


def test_more_confident_english_reading_is_kept() -> None:
    merged = merge_bilingual_ocr([_line("engineer", 0.95)], [_line("engineor", 0.6, lang="ar")])
    assert [m.text for m in merged] == ["engineer"]


def test_lines_found_by_one_model_only_are_kept() -> None:
    merged = merge_bilingual_ocr(
        [_line("I am not human", 0.9, box=(0, 50, 200, 70))],
        [_line("انا مش بني ادم", 0.9, box=(0, 0, 200, 20), lang="ar")],
    )
    assert sorted(m.text for m in merged) == sorted(["I am not human", "انا مش بني ادم"])


class _Engine:
    def __init__(self, lang: str, lines, fail: bool = False) -> None:
        self.languages = frozenset({lang})
        self.model_version = f"fake-{lang}"
        self._lines = lines
        self._fail = fail

    def read(self, image, languages):
        if self._fail:
            raise RuntimeError("boom")
        return list(self._lines)


def test_bilingual_engine_reads_both_and_survives_secondary_failure() -> None:
    en = _Engine("en", [_line("EXIT", 0.9)])
    ar = _Engine("ar", [_line("خروج", 0.9, box=(0, 40, 100, 60), lang="ar")])
    engine = BilingualOcrEngine(en, ar)
    assert engine.languages == frozenset({"en", "ar"})
    assert {m.text for m in engine.read(object(), frozenset({"en"}))} == {"EXIT", "خروج"}
    broken = BilingualOcrEngine(en, _Engine("ar", [], fail=True))
    assert [m.text for m in broken.read(object(), frozenset({"en"}))] == ["EXIT"]


def test_paddle_3_arabic_text_stays_in_logical_unicode_order() -> None:
    output = [{
        "rec_texts": ["الدخول الخروج الاستقبال"],
        "rec_scores": [0.99],
        "rec_boxes": [[0, 0, 300, 40]],
    }]

    lines = parse_paddle_output(output, language="ar")

    assert lines[0].text == "الدخول الخروج الاستقبال"
