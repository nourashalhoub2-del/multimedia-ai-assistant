"""English + Arabic OCR merge (BilingualOcrEngine)."""

from __future__ import annotations

from app.services.vision.adapters import BilingualOcrEngine, merge_bilingual_ocr, parse_paddle_output
from app.services.vision.providers import RawOcrLine
import pytest


def _line(text: str, conf: float, box=(0, 0, 100, 20), lang: str = "en") -> RawOcrLine:
    return RawOcrLine(text, conf, box, False, lang)


def test_arabic_reading_replaces_latin_garbage_for_the_same_box() -> None:
    merged = merge_bilingual_ocr([_line("lal ws", 0.7)], [_line("انا مهندس", 0.6, lang="ar")])
    assert [(m.text, m.language) for m in merged] == [("انا مهندس", "ar")]


def test_more_confident_english_reading_is_kept() -> None:
    merged = merge_bilingual_ocr([_line("engineer", 0.95)], [_line("engineor", 0.6, lang="ar")])
    assert [m.text for m in merged] == ["engineer"]


@pytest.mark.parametrize('confidence', [float('nan'), float('inf'), -0.1, 1.1, True])
@pytest.mark.parametrize('language,text', [('ar', 'خروج'), ('en', 'EXIT')])
def test_bilingual_confidence_validation(confidence, language, text):
    from app.services.vision.providers import InvalidProviderOutput, OcrConfig, normalize_ocr
    with pytest.raises(InvalidProviderOutput):
        normalize_ocr([_line(text, confidence, lang=language)], width=100, height=20,
                      config=OcrConfig(languages=frozenset({'ar', 'en'})))


def test_arabic_unicode_and_low_confidence_filtering():
    from app.services.vision.providers import OcrConfig, normalize_ocr
    lines = normalize_ocr([
        _line('ا\u0654هلاً\u202e\nبكم', 0.95, lang='ar'),
        _line('نص ضعيف', 0.49, lang='ar'),
    ], width=100, height=20, config=OcrConfig(languages=frozenset({'ar', 'en'})))
    assert [line.text for line in lines] == ['أهلاً بكم']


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


@pytest.mark.parametrize(('text', 'expected'), [
    ('CLOSEDالباب', 'الباب CLOSED'),
    ('DOOR CLOSEDالباب', 'الباب DOOR CLOSED'),
    ('الباب مغلق', 'الباب مغلق'), ('DOOR CLOSED', 'DOOR CLOSED'),
    ('CLOSED:الباب', 'CLOSED:الباب'),  # ambiguous punctuation is left untouched
    ('CLOSED،الباب', 'CLOSED،الباب'),
])
def test_mixed_arabic_run_order_preserves_letters_and_latin_words(text, expected):
    from app.services.vision.adapters import _logical_mixed_arabic
    assert _logical_mixed_arabic(text) == expected


def test_merge_is_symmetric_and_keeps_english_when_arabic_model_reads_latin():
    english = _line('DOOR CLOSED', 0.95)
    latin_from_arabic = _line('DOOR CL0SED', 0.99, lang='ar')
    assert merge_bilingual_ocr([english], [latin_from_arabic]) == [english]
    arabic = _line('الباب مغلق', 0.9, lang='ar')
    assert merge_bilingual_ocr([arabic], [_line('garbage', 0.99)]) == [arabic]


@pytest.mark.parametrize('primary_language', ['en', 'ar'])
def test_shared_detector_bilingual_runtime(monkeypatch, tmp_path, primary_language):
    """Real adapter wiring with fake networks: one detector, retry recognition only."""
    import sys
    import types
    np = pytest.importorskip('numpy')
    pytest.importorskip('cv2')
    from app.config import Settings
    from app.services.vision.factory import VisionRuntime
    from app.services.vision.preprocessing import DecodedImage

    calls = {'pipeline': 0, 'recognition': 0, 'loads': 0}
    models = []
    for name in ('PP-OCRv5_mobile_det', 'en_PP-OCRv5_mobile_rec', 'arabic_PP-OCRv5_mobile_rec'):
        directory = tmp_path / name
        directory.mkdir()
        (directory / 'inference.yml').write_text(f'Global:\n  model_name: {name}\n', encoding='utf-8')
        models.append(str(directory))

    class Pipeline:
        def __init__(self, **kwargs):
            calls['loads'] += 1

        def predict(self, bgr, **kwargs):
            calls['pipeline'] += 1
            assert kwargs['text_rec_score_thresh'] == 0
            assert bgr[0, 0].tolist() == [0, 0, 255]
            return [{'rec_texts': ['1'], 'rec_scores': [0.6],
                     'rec_polys': [np.float32([[0, 0], [39, 0], [39, 19], [0, 19]])],
                     'textline_orientation_angles': [1]}]

    class Recognition:
        def __init__(self, **kwargs):
            assert kwargs['model_dir'] == models[2]
            assert kwargs['enable_mkldnn'] is False

        def predict(self, crops, **kwargs):
            calls['recognition'] += 1
            if calls['recognition'] == 1:
                return [{'rec_text': 'noise', 'rec_score': 0.2}]
            return [{'rec_text': 'الباب مغلق', 'rec_score': 0.96}]

    mod = types.ModuleType('paddleocr')
    mod.__version__, mod.PaddleOCR, mod.TextRecognition = '3.4.0', Pipeline, Recognition
    monkeypatch.setitem(sys.modules, 'paddleocr', mod)
    runtime = VisionRuntime(Settings(_env_file=None, VISION_OCR='paddleocr',
        VISION_OCR_LANGUAGE=primary_language,
        VISION_OCR_DET_MODEL_DIR=models[0],
        VISION_OCR_REC_MODEL_DIR=models[1 if primary_language == 'en' else 2],
        VISION_OCR_SECONDARY_REC_MODEL_DIR=models[2 if primary_language == 'en' else 1],
        VISION_DETECTOR='none', EMBEDDING_PROVIDER='none'))
    try:
        pipeline = runtime.pipeline()
        lines, run = pipeline.read_text(DecodedImage(40, 20, bytes([255, 0, 0]) * 800))
        assert run.status == 'ok'
        assert [line.text for line in lines] == ['الباب مغلق']
        assert pipeline.ocr_config.languages == frozenset({'en', 'ar'})
        assert calls == {'pipeline': 1, 'recognition': 2, 'loads': 1}
        def fail(*args, **kwargs):
            raise RuntimeError('secondary unavailable')
        monkeypatch.setattr(pipeline.ocr._secondary, 'predict', fail)
        lines, run = pipeline.read_text(DecodedImage(40, 20, bytes([255, 0, 0]) * 800))
        assert run.status == 'ok'
        assert [(line.text, line.language) for line in lines] == [('1', 'en')]
    finally:
        runtime.shutdown()
