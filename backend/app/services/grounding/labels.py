"""Detector label vocabulary: display names (en/ar), plurals, positions, query matching.

Covers the 80 COCO classes used by standard YOLO models plus a few labels used
by tests/custom models. Unknown labels are shown as-is (never dropped and never
replaced by a guess).

Arabic names are a DRAFT pending native-speaker review (decision L2).
Positions are IMAGE-RELATIVE ("on the left of the view"): the phone's pointing
direction is unknown, so they are not directions relative to the user's body.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from app.schemas.evidence import BoundingBox

AR_LABELS: dict[str, str] = {
    "person": "شخص", "bicycle": "دراجة هوائية", "car": "سيارة", "motorcycle": "دراجة نارية",
    "airplane": "طائرة", "bus": "حافلة", "train": "قطار", "truck": "شاحنة", "boat": "قارب",
    "traffic light": "إشارة مرور", "fire hydrant": "صنبور إطفاء", "stop sign": "إشارة توقف",
    "parking meter": "عداد موقف", "bench": "مقعد", "bird": "طائر", "cat": "قطة", "dog": "كلب",
    "horse": "حصان", "sheep": "خروف", "cow": "بقرة", "elephant": "فيل", "bear": "دب",
    "zebra": "حمار وحشي", "giraffe": "زرافة", "backpack": "حقيبة ظهر", "umbrella": "مظلة",
    "handbag": "حقيبة يد", "tie": "ربطة عنق", "suitcase": "حقيبة سفر", "frisbee": "صحن طائر",
    "skis": "زلاجات", "snowboard": "لوح تزلج على الثلج", "sports ball": "كرة",
    "kite": "طائرة ورقية", "baseball bat": "مضرب بيسبول", "baseball glove": "قفاز بيسبول",
    "skateboard": "لوح تزلج", "surfboard": "لوح ركوب الأمواج", "tennis racket": "مضرب تنس",
    "bottle": "زجاجة", "wine glass": "كأس", "cup": "كوب", "fork": "شوكة", "knife": "سكين",
    "spoon": "ملعقة", "bowl": "وعاء", "banana": "موزة", "apple": "تفاحة", "sandwich": "شطيرة",
    "orange": "برتقالة", "broccoli": "بروكلي", "carrot": "جزرة", "hot dog": "نقانق",
    "pizza": "بيتزا", "donut": "دونات", "cake": "كعكة", "chair": "كرسي", "couch": "أريكة",
    "potted plant": "نبتة في أصيص", "bed": "سرير", "dining table": "طاولة", "toilet": "مرحاض",
    "tv": "تلفاز", "laptop": "حاسوب محمول", "mouse": "فأرة حاسوب", "remote": "جهاز تحكم",
    "keyboard": "لوحة مفاتيح", "cell phone": "هاتف محمول", "microwave": "ميكروويف",
    "oven": "فرن", "toaster": "محمصة", "sink": "مغسلة", "refrigerator": "ثلاجة", "book": "كتاب",
    "clock": "ساعة", "vase": "مزهرية", "scissors": "مقص", "teddy bear": "دب محشو",
    "hair drier": "مجفف شعر", "toothbrush": "فرشاة أسنان", "door": "باب", "road": "طريق",
    "stairs": "درج", "table": "طاولة",
}

# Display-only Arabic names for extra YOLO-World labels (window, wall, ...). Kept separate
# from AR_LABELS, which also defines the object vocabulary used to reject ungrounded answers.
AR_DISPLAY_EXTRA: dict[str, str] = {
    "closed door": "باب مغلق",
    "open door": "باب مفتوح",
    "window": "نافذة",
    "staircase": "سلّم",
    "elevator": "مصعد",
    "escalator": "سلّم متحرك",
    "exit sign": "لافتة مخرج",
    "sign": "لافتة",
    "wall": "حائط",
    "desk": "مكتب",
    "bag": "حقيبة",
    "trash can": "سلة مهملات",
    "door handle": "مقبض باب",
    "light switch": "مفتاح إنارة",
    "curtain": "ستارة",
    "shelf": "رف",
    "cabinet": "خزانة",
    "box": "صندوق",
    "shoe": "حذاء",
    "fan": "مروحة",
    "mirror": "مرآة",
    "pillar": "عمود",
    "ramp": "منحدر",
    "pole": "عمود",
    "fire extinguisher": "طفاية حريق",
    "handrail": "درابزين",
    "crosswalk": "ممر مشاة",
    "curb": "حافة الرصيف",
    "power outlet": "مقبس كهرباء",
    "stroller": "عربة أطفال",
    "wheelchair": "كرسي متحرك",
}

_EN_PLURAL = {
    "person": "people", "bus": "buses", "knife": "knives", "mouse": "mice", "sheep": "sheep",
    "skis": "pairs of skis", "scissors": "pairs of scissors", "wine glass": "wine glasses",
    "couch": "couches", "sandwich": "sandwiches", "toothbrush": "toothbrushes",
    "hot dog": "hot dogs", "bench": "benches", "stairs": "stairs", "broccoli": "broccoli",
    "glass": "glasses", "dish": "dishes", "box": "boxes",
}

# Extra query words -> canonical label. Keys are lowercase, Arabic without harakat.
SYNONYMS: dict[str, str] = {
    "people": "person", "someone": "person", "somebody": "person", "man": "person", "woman": "person",
    "men": "person", "women": "person", "child": "person", "kid": "person", "pedestrian": "person",
    "bike": "bicycle", "motorbike": "motorcycle", "plane": "airplane", "lorry": "truck",
    "phone": "cell phone", "mobile": "cell phone", "smartphone": "cell phone",
    "television": "tv", "sofa": "couch", "fridge": "refrigerator", "table": "dining table",
    "plant": "potted plant", "bag": "handbag", "ball": "sports ball", "glass": "wine glass",
    "mug": "cup", "computer": "laptop", "doorway": "door", "traffic signal": "traffic light",
    "أشخاص": "person", "شخص": "person", "رجل": "person", "امرأة": "person", "طفل": "person", "أحد": "person",
    "هاتف": "cell phone", "جوال": "cell phone", "موبايل": "cell phone", "تلفزيون": "tv",
    "كنبة": "couch", "براد": "refrigerator", "دراجة": "bicycle", "حقيبة": "handbag",
    "طاولة": "dining table", "اشارة مرور": "traffic light", "اشارة توقف": "stop sign",
    "كاس": "wine glass", "فنجان": "cup", "سياره": "car", "اوتوبيس": "bus", "باص": "bus",
    # Arabic broken plurals (draft, L2 review)
    "كراسي": "chair", "ابواب": "door", "سيارات": "car", "ناس": "person", "كتب": "book",
    "زجاجات": "bottle", "اكواب": "cup", "طاولات": "dining table", "حافلات": "bus",
    "دراجات": "bicycle", "كلاب": "dog", "قطط": "cat", "مقاعد": "bench", "شاحنات": "truck",
    "هواتف": "cell phone", "حقائب": "handbag", "اشارات مرور": "traffic light",
    "لابتوب": "laptop", "لاب توب": "laptop", "كمبيوتر": "laptop",
    "حاسوب": "laptop", "حاسوبا": "laptop",
    "كوبايات": "cup", "كوبات": "cup", "كوبا": "cup",
}


def _strip_ar(text: str) -> str:
    text = re.sub(r"[ـً-ْ]", "", text)
    return text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه")


def display_label(label: str, language: str) -> str:
    if language == "ar":
        return AR_LABELS.get(label) or AR_DISPLAY_EXTRA.get(label, label)
    return label


def with_article(label: str) -> str:
    return ("an " if label[:1] in "aeiou" else "a ") + label


def plural(label: str) -> str:
    if label in _EN_PLURAL:
        return _EN_PLURAL[label]
    if label.endswith(("s", "x", "ch", "sh")):
        return label + "es"
    if label.endswith("y") and label[-2:-1] not in "aeiou":
        return label[:-1] + "ies"
    return label + "s"


def position(bbox: BoundingBox) -> str:
    """'left' | 'middle' | 'right' from the box centre (image-relative)."""
    cx = (bbox.x_min + bbox.x_max) / 2
    if cx < 1 / 3:
        return "left"
    if cx > 2 / 3:
        return "right"
    return "middle"


POSITION_TEXT = {
    "en": {"left": "on the left", "middle": "in the middle", "right": "on the right"},
    "ar": {"left": "على اليسار", "middle": "في الوسط", "right": "على اليمين"},
}


def describe_group(label: str, count: int, where: str, language: str) -> str:
    pos = POSITION_TEXT["ar" if language == "ar" else "en"][where]
    if language == "ar":
        from app.services.grounding.arabic import arabic_count

        name = display_label(label, "ar")
        return f"{name} {pos}" if count == 1 else f"{arabic_count(label, count, name)} {pos}"
    name = with_article(label) if count == 1 else f"{count} {plural(label)}"
    return f"{name} {pos}"


def find_requested_label(question_norm: str, vocabulary: Iterable[str]) -> str | None:
    """Return the canonical detector label the question asks about, or None.

    Matching is on whole words / phrases only; the longest match wins, so
    'stop sign' beats 'sign'. Arabic is compared without hamza/ta-marbuta variants.
    """
    q_ar = _strip_ar(question_norm)
    candidates: dict[str, str] = {}
    for label in set(vocabulary) | set(AR_LABELS):
        candidates[label] = label
        if label.endswith("y") or not label.endswith("s"):
            candidates[plural(label)] = label
        if label in AR_LABELS:
            candidates[_strip_ar(AR_LABELS[label])] = label
    for word, label in SYNONYMS.items():
        candidates[_strip_ar(word)] = label
    best: tuple[int, str] | None = None
    for phrase, label in candidates.items():
        if not phrase:
            continue
        haystack = q_ar if re.search(r"[؀-ۿ]", phrase) else question_norm
        # Arabic: allow the definite article (ال) and attached prepositions.
        if re.search(r"[؀-ۿ]", phrase):
            pattern = r"(?:^|\s)(?:[وفبلك]?ال|[وفبلك])?" + re.escape(phrase) + r"(?:$|[\s؟?.,!])"
        else:
            pattern = r"\b" + re.escape(phrase) + r"\b"
        if re.search(pattern, haystack):
            if best is None or len(phrase) > best[0]:
                best = (len(phrase), label)
    return best[1] if best else None
