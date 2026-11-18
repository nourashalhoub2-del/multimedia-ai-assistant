"""Turn a verified SmolVLM answer into one short, complete sentence for a blind user.

SmolVLM-256M answers tersely ("Exit.", "ROOM 204", "chair."). After the answer
has passed ``verify_answer``, this module rewrites it from the structured
evidence the answer cited, never from free model text:

* text questions -> the OCR lines the answer cited, quoted verbatim;
* object questions -> the detector labels the answer named (only confident
  detections pass verification), with a confidence word and a count.

So the spoken sentence contains nothing the pipeline did not observe. A frame
flagged dark/blurry/overexposed adds a caveat. No positions relative to the
user's body and no safety or navigation wording are ever produced.

Arabic strings are a DRAFT pending native-speaker review (decision L2).
"""

from __future__ import annotations

import re

from app.services.grounding.evidence import EvidenceSelection
from app.services.grounding.labels import display_label, plural, with_article
from app.services.vlm.smol_vlm_grounding import _TOKEN, mentioned_labels, normalize

HIGH_CONFIDENCE = 0.85

TEXT = {
    "en": {
        "read": 'I can see text that says "{text}".',
        "objects": "I can see {items}.",
        "find_yes": "Yes, I can see {items}.",
        "count": "I can count {items}.",
        "high": "detected with high confidence",
        "medium": "detected with medium confidence",
        "ocr_medium": " I am not fully sure of the reading.",
        "and": " and ",
        "image_too_dark": " Note: the image is dark, so I may have missed something.",
        "image_blurry": " Note: the image is blurry, so I may have missed something.",
        "image_overexposed": " Note: the image is very bright, so I may have missed something.",
    },
    # DRAFT Arabic — pending native-speaker review.
    "ar": {
        "read": "أرى نصاً مكتوباً فيه: «{text}».",
        "objects": "أرى {items}.",
        "find_yes": "نعم، أرى {items}.",
        "count": "أعدّ {items}.",
        "high": "بثقة عالية",
        "medium": "بثقة متوسطة",
        "ocr_medium": " لست متأكداً تماماً من القراءة.",
        "and": " و",
        "image_too_dark": " ملاحظة: الصورة مظلمة، لذلك ربما فاتني شيء.",
        "image_blurry": " ملاحظة: الصورة غير واضحة، لذلك ربما فاتني شيء.",
        "image_overexposed": " ملاحظة: الصورة ساطعة جداً، لذلك ربما فاتني شيء.",
    },
}
_QUALITY_ORDER = ("image_too_dark", "image_blurry", "image_overexposed")


def _cited_lines(answer_norm: str, selection: EvidenceSelection):
    frame = selection.current[0] if selection.current else selection.frames[0]
    cited = []
    for line in frame.ocr_lines:
        text = normalize(line.text)
        if not text:
            continue
        tokens = _TOKEN.findall(text)
        if text in answer_norm or any(
            re.search(r"(?<![\w])" + re.escape(t) + r"(?![\w])", answer_norm)
            for t in tokens
            if len(t) >= 3 or any(ch.isdigit() for ch in t)
        ):
            cited.append(line)
    return cited or list(frame.ocr_lines)


def _item(label: str, count: int, language: str) -> str:
    if language == "ar":
        name = display_label(label, "ar")
        return name if count == 1 else f"{name} ({count})"
    return with_article(label) if count == 1 else f"{count} {plural(label)}"


def _join(parts: list[str], t: dict) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    if t is TEXT["ar"]:
        return t["and"].join(parts)
    return ", ".join(parts[:-1]) + t["and"] + parts[-1]


def format_answer(
    answer: str,
    selection: EvidenceSelection,
    *,
    target: str | None,
    language: str,
    min_confidence: float,
) -> str:
    """One complete sentence naming the evidence a verified answer cited."""
    lang = language if language in TEXT else "en"
    t = TEXT[lang]
    frame = selection.current[0] if selection.current else selection.frames[0]
    intent = selection.intent
    answer_norm = normalize(answer)

    if intent in ("read_text", "text_presence"):
        lines = _cited_lines(answer_norm, selection)
        sentence = t["read"].format(text=" ".join(line.text.strip() for line in lines))
        if min(line.confidence for line in lines) < HIGH_CONFIDENCE:
            sentence += t["ocr_medium"]
    else:
        confident = [d for d in frame.detections if d.confidence >= min_confidence]
        if intent in ("find", "count") and target is not None:
            labels = [target]
        else:
            named = set().union(*mentioned_labels(answer)) if mentioned_labels(answer) else set()
            labels = [lbl for lbl in dict.fromkeys(d.label for d in confident) if lbl in named]
            labels = labels or list(dict.fromkeys(d.label for d in confident))[:1]
        parts = []
        for label in labels:
            dets = [d for d in confident if d.label == label]
            if not dets:
                continue
            word = t["high"] if max(d.confidence for d in dets) >= HIGH_CONFIDENCE else t["medium"]
            parts.append(f"{_item(label, len(dets), lang)}, {word}" if len(labels) == 1 else
                         f"{_item(label, len(dets), lang)} ({word})")
        items = _join(parts, t)
        key = {"find": "find_yes", "count": "count"}.get(intent, "objects")
        sentence = t[key].format(items=items)

    for code in _QUALITY_ORDER:
        if code in frame.quality_issues:
            sentence += t[code]
            break
    return sentence
