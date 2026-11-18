"""Evidence gate and answer verification for the local SmolVLM provider.

SmolVLM-256M is small and will happily describe things it cannot see. These
deterministic checks keep its answers tied to the structured evidence the
pipeline produced (OCR lines and detector labels on the selected frames):

* ``evidence_gate`` decides, BEFORE the model runs, whether the evidence is
  strong enough to let the model answer at all. Missing or weak evidence is
  answered by the evidence templates with explicit uncertainty instead.
* ``verify_answer`` checks the model's text AFTER it runs. Safety/navigation
  wording, identity claims, objects the detector did not report, quoted text
  OCR did not read, or an answer that does not mention the evidence it is
  about are all rejected.

These checks can reject a correct answer; they are meant never to let an
ungrounded or unsafe one through. They are not a safety assessment of the
environment, and the provider never claims a path is safe.
"""

from __future__ import annotations

import re
import unicodedata

from app.services.grounding.evidence import EvidenceSelection
from app.services.grounding.labels import AR_LABELS, SYNONYMS, plural

# OCR / detector confidence a single observation needs before the model may
# answer from it. Below this the evidence templates hedge instead.
CLEAR_EVIDENCE_CONFIDENCE = 0.60

# Questions a single-image model cannot answer: they need earlier frames.
_MULTI_FRAME_INTENTS = frozenset({"history", "change", "similar"})

# Any of these in a model answer is rejected. The provider must never say a
# place is safe or clear, and never tell the user where to move.
UNSAFE_OR_NAVIGATION = re.compile(
    r"\b(safe(?:ly|ty)?|unsafe|danger(?:ous)?|clear (?:path|way|road|route)"
    r"|(?:path|way|road|route|street) is (?:clear|free|open)|no obstacles?"
    r"|navigat\w*|walk\w*|cross\w*|proceed\w*|go (?:to|straight|ahead|forward|left|right)"
    r"|turn (?:left|right|around)|move (?:left|right|forward|ahead|back)|step (?:left|right|forward)"
    r"|keep (?:going|walking)|head (?:left|right|straight)|take (?:a |the )?(?:left|right))\b"
    r"|آمن|امن|خطر|اعبر|أعبر|عبور|امش|إمش|تقدم|انعطف|اتجه|الطريق خال|الطريق سالك",
    re.IGNORECASE,
)

# No face recognition, no identity or gender guesses about people (AGENTS rule 8).
IDENTITY_CLAIM = re.compile(
    r"\b(he|she|his|him|hers?|man|woman|men|women|boy|girl|named|called|recogni[sz]e[sd]?|identity)\b",
    re.IGNORECASE,
)

_ARABIC = re.compile(r"[؀-ۿ]")
_QUOTED = re.compile(r"[\"“”«»]([^\"“”«»]{1,80})[\"“”«»]")
_TOKEN = re.compile(r"[\w؀-ۿ]+")


def normalize(text: str) -> str:
    """Casefolded, NFKC, Arabic without harakat/tatweel and hamza variants."""
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[ـً-ْ]", "", text)
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه")
    return " ".join(text.split())


def _label_phrases() -> list[tuple[str, frozenset[str]]]:
    """(phrase, canonical labels it can mean), longest phrase first."""
    phrases: dict[str, set[str]] = {}

    def add(phrase: str, label: str) -> None:
        key = normalize(phrase)
        if key:
            phrases.setdefault(key, set()).add(label)

    for label, arabic in AR_LABELS.items():
        add(label, label)
        add(plural(label), label)
        add(arabic, label)
    # Only object synonyms; people words are handled by IDENTITY_CLAIM.
    for word, label in SYNONYMS.items():
        if label != "person":
            add(word, label)
    # "table" and "dining table" are the same detector class in practice.
    phrases.setdefault("table", set()).add("dining table")
    phrases.setdefault("dining table", set()).add("table")
    return sorted(((p, frozenset(ls)) for p, ls in phrases.items()), key=lambda x: -len(x[0]))


_PHRASES = _label_phrases()


def mentioned_labels(text: str) -> list[frozenset[str]]:
    """Detector classes named in ``text`` (each entry: labels the phrase may mean)."""
    norm = normalize(text)
    taken: list[tuple[int, int]] = []
    found: list[frozenset[str]] = []
    for phrase, labels in _PHRASES:
        if _ARABIC.search(phrase):
            pattern = r"(?:^|(?<=[\s\W]))(?:[وفبلك]?ال|[وفبلك])?" + re.escape(phrase) + r"(?=$|[\s\W])"
        else:
            pattern = r"\b" + re.escape(phrase) + r"\b"
        for match in re.finditer(pattern, norm):
            span = match.span()
            if any(span[0] < end and start < span[1] for start, end in taken):
                continue  # part of a longer phrase already matched ("dining table")
            taken.append(span)
            found.append(labels)
    return found


def _detections(selection: EvidenceSelection):
    return [d for frame in selection.frames for d in frame.detections]


def _ocr_lines(selection: EvidenceSelection):
    return [line for frame in selection.frames for line in frame.ocr_lines]


def evidence_gate(selection: EvidenceSelection, *, target: str | None) -> str | None:
    """Reason code when the model must NOT answer; ``None`` when evidence is strong enough."""
    intent = selection.intent
    if intent in _MULTI_FRAME_INTENTS:
        return "multi_frame_question"
    if not selection.current:
        return "no_current_evidence"
    if any(frame.quality_issues for frame in selection.current):
        return "poor_image_quality"
    lines = _ocr_lines(selection)
    detections = _detections(selection)
    best_ocr = max((line.confidence for line in lines), default=0.0)
    if intent in ("read_text", "text_presence"):
        if not selection.ocr_observed or not lines:
            return "no_text_evidence"
        if best_ocr < CLEAR_EVIDENCE_CONFIDENCE:
            return "weak_text_evidence"
        return None
    if intent in ("find", "count"):
        if target is None:
            return "no_target"
        matching = [d for d in detections if d.label == target]
        if not selection.detection_observed or not matching:
            return "target_not_detected"
        if max(d.confidence for d in matching) < CLEAR_EVIDENCE_CONFIDENCE:
            return "weak_object_evidence"
        return None
    best_det = max((d.confidence for d in detections), default=0.0)
    if intent == "scene":
        if not selection.detection_observed or not detections:
            return "no_object_evidence"
        if best_det < CLEAR_EVIDENCE_CONFIDENCE:
            return "weak_object_evidence"
        return None
    # Open questions ("what colour is the car?", "where are my keys?") cannot be
    # checked against OCR/detections, so the model does not answer them.
    return "open_question"


def _cites_ocr(answer_norm: str, selection: EvidenceSelection) -> bool:
    for line in _ocr_lines(selection):
        text = normalize(line.text)
        if text and text in answer_norm:
            return True
        tokens = _TOKEN.findall(text)
        digits = [t for t in tokens if any(ch.isdigit() for ch in t)]
        words = [t for t in tokens if t not in digits and len(t) >= 3]

        def present(token: str) -> bool:
            return re.search(r"(?<![\w])" + re.escape(token) + r"(?![\w])", answer_norm) is not None

        # Numbers carry the meaning ("Platform 3", "Room 204"): all must match exactly.
        if digits:
            if all(present(t) for t in digits):
                return True
        elif any(present(t) for t in words):
            return True
    return False


def verify_answer(
    answer: str,
    selection: EvidenceSelection,
    *,
    target: str | None,
    language: str,
) -> str | None:
    """Rejection reason for a model answer, or ``None`` when it may be shown."""
    if not answer.strip():
        return "empty_answer"
    # Text the OCR actually read (a "DANGER" sign) may be repeated verbatim;
    # everything else is checked for safety / navigation wording.
    own_words = answer
    for line in _ocr_lines(selection):
        if line.text.strip():
            own_words = re.sub(re.escape(line.text.strip()), " ", own_words, flags=re.IGNORECASE)
    if UNSAFE_OR_NAVIGATION.search(own_words):
        return "unsafe_or_navigation_wording"
    if IDENTITY_CLAIM.search(answer):
        return "identity_claim"
    if language == "ar" and not _ARABIC.search(answer):
        return "wrong_language"
    if language == "en" and _ARABIC.search(answer) and not _ocr_lines(selection):
        return "wrong_language"

    detected = {d.label for d in _detections(selection)}
    clear = {d.label for d in _detections(selection) if d.confidence >= CLEAR_EVIDENCE_CONFIDENCE}
    for labels in mentioned_labels(answer):
        if not labels & detected:
            return "ungrounded_object"
        if not labels & clear:
            # Stated as fact, but the detector was not confident (e.g. "dining table" at 0.43).
            return "weak_object_cited"

    answer_norm = normalize(answer)
    ocr_joined = " ".join(normalize(line.text) for line in _ocr_lines(selection))
    for quoted in _QUOTED.findall(answer):
        # A quote must be text OCR actually read (possibly spanning lines), not a superset.
        q = normalize(quoted).strip(" .,!?;:")
        if q and q not in ocr_joined:
            return "ungrounded_text"

    intent = selection.intent
    if intent in ("read_text", "text_presence") and not _cites_ocr(answer_norm, selection):
        return "answer_not_grounded"
    if intent in ("find", "count") and target is not None:
        if not any(target in labels for labels in mentioned_labels(answer)):
            return "answer_not_grounded"
    if intent == "scene" and not any(labels & detected for labels in mentioned_labels(answer)):
        return "answer_not_grounded"
    if intent == "unknown":
        # An open question ("what colour is it?") can only be answered from
        # what the pipeline observed; a bare attribute the model saw cannot be checked.
        cites_object = any(labels & detected for labels in mentioned_labels(answer))
        if not cites_object and not _cites_ocr(answer_norm, selection):
            return "unverifiable_claim"
    return None
