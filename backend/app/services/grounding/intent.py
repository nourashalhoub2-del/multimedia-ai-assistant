"""Question intent classification (English + Arabic keywords; deterministic)."""

from __future__ import annotations

import re
import unicodedata
from datetime import timedelta
from typing import Literal

Intent = Literal[
    "door_state",
    "safety",  # "is it safe to cross?" -> never answered affirmatively
    "change",  # "what changed?"
    "similar",  # "did I see something like this before?" (CLIP/pgvector)
    "history",  # "what did you see earlier?", "when did you see X?"
    "historical_text",  # retained OCR, independent of the current camera
    "text_presence",  # "is there any text?"
    "read_text",  # "read the sign"
    "appearance",  # central colour / luminance
    "scene",  # "what is in front of me?", "what objects can you see?"
    "spatial",  # objects beside a named anchor in the current image
    "find",  # "is there a chair?", "where is the door?" (needs a known label)
    "count",  # "how many chairs?" (needs a known label)
    "unknown",
]

_COUNT_CUE = re.compile(
    r"\b(how many|number of|count)\b|كم عدد|(?:^|\s)(?:كم|قديش|عد|عدد)\s"
)

_ROOM_NUMBER = re.compile(
    r"\b(?:room(?:'s)? (?:number|no\.?)|number (?:of|on|for) (?:the |this )?room)\b"
    r"|(?:رقم|نمرة) (?:هذه |هاي )?(?:الغرفة|الغرفه|غرفة|غرفه)|(?:الغرفة|الغرفه|غرفة|غرفه)\s+(?:رقمها|نمرتها)"
)


def is_room_number_question(question: str) -> bool:
    return bool(_ROOM_NUMBER.search(normalize_question(question)))

# Memory ("seen before") questions. Kept as one alternation so the intent pattern
# and the yes/no history-presence pattern accept exactly the same phrasings.
_SEEN_VERBS = (
    r"(?:did|have|had) (?:you|u) (?:see|seen|saw|notice|noticed|spot|spotted|come across)"
    r"|do you see (?:\w+ ){0,4}before|(?:have|had) (?:you|u) ever seen|you seen|seen an?"
)
_SEEN_PHRASES = r"|\b(?:" + _SEEN_VERBS + r")\b"

_PATTERNS: list[tuple[Intent, re.Pattern[str]]] = [
    (
        "safety",
        re.compile(
            r"\b(safe|dangerous|danger|cross the (road|street)|clear path|can i (walk|go|cross))\b"
            r"|\b(path|way|road|street|route) (is |looks |seems )?(clear|free)\b"
            r"|\bis the (path|way|road|street|route) (clear|free|open)\b"
            r"|آمن|خطر|أعبر|اعبر",
        ),
    ),
    ("door_state", re.compile(
        r"^(?=.*(?:\bdoor\b|باب))(?=.*(?:\b(?:open|opened|closed|close|shut|locked)\b|مفتوح|مسكر|مغلق|مقفل)).*$"
        r"|\bis there a door\b"
        r"|(?:هل )?الباب (?:مفتوح|مغلق|مسكر)|(?:^|\s)في باب(?:\s|$|[؟?])|هل يوجد باب"
    )),
    ("read_text", re.compile(
        r"^(?=.*(?:\b(?:now|currently)\b|الآن|الان|هلق|هلأ))"
        r"(?=.*(?:\b(?:text|read|writing|room number)\b|اقرأ|اقرا|قرأت|قرات|نص|رقم الغرفة)).*$"
    )),
    (
        "historical_text",
        re.compile(
            r"^(?=.*(?:\b(?:earlier|before|previously|last time|past|ever|what was|which was|did (?:you|i) (?:read|see)|have (?:you|i) (?:read|seen))\b|من قبل|سابقا|قرأت|قرات|(?:شو|ما|ماذا) كانت?|هل (?:رأيت|رايت|شاهدت)|سبق.*(?:رأيت|رايت|شاهدت)|قبل شوي|قبل قليل))"
            r"(?=.*(?:\b(?:text|read|word|words|phrase|written|writing|room(?:'s)? (?:number|no)|number of (?:the )?room)\b|قرأت|قرات|نص|النص|كتابة|كلمة|كلمات|عبارة|(?:رقم|نمرة) (?:الغرفة|الغرفه|غرفة|غرفه))).*$"
        ),
    ),
    ("read_text", _ROOM_NUMBER),
    (
        "change",
        re.compile(r"\b(what (has )?changed|anything (new|different)|what'?s different)\b|تغير|تغيّر|اختلف"),
    ),
    (
        "similar",
        re.compile(
            r"\b(similar|look(?:ed)? like|same as|seen before|like that|resemble)\b"
            r"|شبيه|يشبه|مشابه",
        ),
    ),
    (
        "history",
        re.compile(
            r"\b(earlier|before|previously|last time|when did you see|what did you see)\b"
            # Task 46: past-tense "did I pass / have I seen / was there" are history questions.
            r"|\b(did i (pass|see|walk (past|by))|have (i|you) (seen|passed)|what did i (pass|walk past)"
            r"|was there|were there)\b"
            # "Seen before" phrasings, plus common Whisper mishearings ("did you saw").
            + _SEEN_PHRASES +
            r"|هل مررت|مررت ب|هل رأيت|هل رايت|هل شاهدت|سبق.*(?:رأيت|رايت|شاهدت|شفت)"
            r"|سابقا|سابقاً|من قبل|قبل قليل|قبل شوي|متى رأيت|ماذا رأيت|شفت",
        ),
    ),
    (
        "text_presence",
        re.compile(r"\b(is there|are there|any)\b.*\b(text|writing|words|sign)\b|هل يوجد (نص|كتابة)"),
    ),
    ("read_text", re.compile(r"\b(read|sign|text|says?|written|label)\b|اقرأ|إقرأ|اقرا|لافتة|لوحة|مكتوب|نص")),
    (
        "appearance",
        re.compile(r"\b(colou?r|what shade|dark here|bright here|how dark|how bright)\b|لون|اللون|مظلم|معتم|ساطع|إضاءة"),
    ),
    ("count", _COUNT_CUE),
    (
        "spatial",
        re.compile(r"\b(next to|near|beside)\b"),
    ),
    (
        "scene",
        re.compile(
            r"\b(in (?:the )?front|around me|what (do|can) you see|what objects|what is (this|that|here)|describe)\b"
            r"|\b(what('?s| is) (happening|going on|visible)|explain (this|the) (scene|image|picture)|what (is|can you see) in (this|the) (image|picture)|understand (this|the) scene)\b"
            r"|\b(what am i looking at|tell me about (this|the) (scene|image|picture)|what can you tell me about (this|the) (scene|image|picture))\b"
            r"|ما الذي تراه|ماذا يوجد|شو شايف|اشرح.*(الصورة|المشهد)"
            r"|أمامي|امامي|قدامي|حولي|ماذا ترى|ما هذا|صف|شو في|شو(?: عم)? تشوف",
        ),
    ),
]


def normalize_question(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    # Arabic: strip tatweel and harakat so keyword matching is robust.
    text = re.sub(r"[ـً-ْ]", "", text)
    return " ".join(text.split())


def classify(question: str) -> Intent:
    q = normalize_question(question)
    for intent, pattern in _PATTERNS:
        if pattern.search(q):
            return intent
    return "unknown"


_FIND_CUE = re.compile(
    r"\b(is there|are there|do you see|can you see|where('s| is| are)?|find|any|see (a|an|the|any))\b"
    r"|هل يوجد|هل توجد|هل ترى|هل تري|اين|أين|ابحث|يوجد|(?:^|\s)في\s"
)


# A historical yes/no question must not be answered with a history inventory.
_HISTORY_PRESENCE = re.compile(
    r"^(?:did (?:you|i) (?:see|pass)|have (?:you|i) (?:seen|passed)|was there|were there"
    r"|" + _SEEN_VERBS + r")\b"
    r"|^(?:هل\s+)?(?:رأيت|رايت|شفت)\b"
)


def is_history_presence_question(question: str) -> bool:
    return bool(_HISTORY_PRESENCE.search(normalize_question(question)))


_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_WORD_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "five": 5, "ten": 10, "fifteen": 15,
                 "twenty": 20, "thirty": 30, "few": 3}
_EN_WINDOW = re.compile(
    r"\b(?:last|past|previous)\s+(?:(\d{1,3}|a|an|one|two|three|five|ten|fifteen|twenty|thirty|few)\s+)?"
    r"(seconds?|secs?|minutes?|mins?|hours?)\b"
)
_AR_WINDOW = re.compile(r"(?:اخر|آخر|خلال)\s+(?:(\d{1,3})\s+)?(ثانيه|ثانية|ثوان|ثواني|دقيقه|دقيقة|دقائق|ساعه|ساعة|ساعات)")
MAX_WINDOW = timedelta(hours=24)


def parse_time_window(question: str) -> timedelta | None:
    """'in the last 5 minutes' / 'آخر ٥ دقائق' -> timedelta. None when absent.

    Bounded to 24 h; a bare unit ('the last minute') means one unit.
    """
    q = normalize_question(question).translate(_ARABIC_DIGITS)
    m = _EN_WINDOW.search(q)
    if m:
        raw, unit = m.group(1), m.group(2)
        n = _WORD_NUMBERS.get(raw, None) if raw and not raw.isdigit() else int(raw) if raw else 1
    else:
        m = _AR_WINDOW.search(q)
        if not m:
            return None
        n, unit = (int(m.group(1)) if m.group(1) else 1), m.group(2)
    if not n:
        return None
    if unit.startswith(("sec", "ثان", "ثو")):
        delta = timedelta(seconds=n)
    elif unit.startswith(("hour", "ساع")):
        delta = timedelta(hours=n)
    else:
        delta = timedelta(minutes=n)
    return min(delta, MAX_WINDOW)


def classify_with_target(question: str, vocabulary) -> tuple[Intent, str | None]:
    """Intent plus the detector label the question is about (if any).

    ``find`` is only returned when a known label is named, e.g. "is there a
    chair?"; otherwise the base intent stands. History questions keep their
    intent but carry the label so earlier sightings can be filtered.
    """
    from app.services.grounding.labels import find_requested_label

    base = classify(question)
    if base in ("safety", "change", "historical_text", "door_state") or is_room_number_question(question):
        return base, None
    q = normalize_question(question)
    label = find_requested_label(q, vocabulary)
    if base == "history":
        return base, label
    if base == "count":
        return base, label
    if base == "spatial":
        # Match the anchor after the relation, not a longer object name elsewhere.
        anchor = re.split(r"\b(?:next to|near|beside)\b", q, maxsplit=1)[-1]
        return base, find_requested_label(anchor, vocabulary)
    if label is None:
        return base, None
    if _COUNT_CUE.search(q):
        return "count", label
    if base in ("read_text", "text_presence") and "sign" not in label and "إشارة" not in label:
        return base, None
    if _FIND_CUE.search(q):
        return "find", label
    return base, None
