"""Short, grammatical Modern Standard Arabic for counts and durations (TTS-friendly).

Counted phrases are nominative and use number words, never "كرسي (2)":
"باب واحد", "كرسيان", "ثلاثة كراسٍ", "ثلاث طاولات", "أحد عشر من الكراسي".
Number words take the opposite gender of the counted noun for 3-10.
"""

from __future__ import annotations

# canonical label -> (singular used for counting, dual, plural for 3-10, "m"|"f")
AR_FORMS: dict[str, tuple[str, str, str, str]] = {
    "person": ("شخص", "شخصان", "أشخاص", "m"),
    "chair": ("كرسي", "كرسيان", "كراسٍ", "m"),
    "door": ("باب", "بابان", "أبواب", "m"),
    "closed door": ("باب مغلق", "بابان مغلقان", "أبواب مغلقة", "m"),
    "open door": ("باب مفتوح", "بابان مفتوحان", "أبواب مفتوحة", "m"),
    "dining table": ("طاولة", "طاولتان", "طاولات", "f"),
    "table": ("طاولة", "طاولتان", "طاولات", "f"),
    "desk": ("مكتب", "مكتبان", "مكاتب", "m"),
    "bottle": ("زجاجة", "زجاجتان", "زجاجات", "f"),
    "cup": ("كوب", "كوبان", "أكواب", "m"),
    "wine glass": ("كأس", "كأسان", "كؤوس", "f"),
    "bowl": ("وعاء", "وعاءان", "أوعية", "m"),
    "car": ("سيارة", "سيارتان", "سيارات", "f"),
    "bus": ("حافلة", "حافلتان", "حافلات", "f"),
    "truck": ("شاحنة", "شاحنتان", "شاحنات", "f"),
    "bicycle": ("دراجة هوائية", "دراجتان هوائيتان", "دراجات هوائية", "f"),
    "motorcycle": ("دراجة نارية", "دراجتان ناريتان", "دراجات نارية", "f"),
    "laptop": ("حاسوب محمول", "حاسوبان محمولان", "حواسيب محمولة", "m"),
    "cell phone": ("هاتف محمول", "هاتفان محمولان", "هواتف محمولة", "m"),
    "tv": ("تلفاز", "تلفازان", "أجهزة تلفاز", "m"),
    "keyboard": ("لوحة مفاتيح", "لوحتا مفاتيح", "لوحات مفاتيح", "f"),
    "mouse": ("فأرة حاسوب", "فأرتا حاسوب", "فأرات حاسوب", "f"),
    "remote": ("جهاز تحكم", "جهازا تحكم", "أجهزة تحكم", "m"),
    "book": ("كتاب", "كتابان", "كتب", "m"),
    "clock": ("ساعة", "ساعتان", "ساعات", "f"),
    "window": ("نافذة", "نافذتان", "نوافذ", "f"),
    "handbag": ("حقيبة", "حقيبتان", "حقائب", "f"),
    "bag": ("حقيبة", "حقيبتان", "حقائب", "f"),
    "backpack": ("حقيبة ظهر", "حقيبتا ظهر", "حقائب ظهر", "f"),
    "suitcase": ("حقيبة سفر", "حقيبتا سفر", "حقائب سفر", "f"),
    "dog": ("كلب", "كلبان", "كلاب", "m"),
    "cat": ("قطة", "قطتان", "قطط", "f"),
    "bird": ("طائر", "طائران", "طيور", "m"),
    "bench": ("مقعد", "مقعدان", "مقاعد", "m"),
    "couch": ("أريكة", "أريكتان", "أرائك", "f"),
    "bed": ("سرير", "سريران", "أسرّة", "m"),
    "box": ("صندوق", "صندوقان", "صناديق", "m"),
    "sign": ("لافتة", "لافتتان", "لافتات", "f"),
    "exit sign": ("لافتة مخرج", "لافتتا مخرج", "لافتات مخرج", "f"),
    "shelf": ("رف", "رفّان", "رفوف", "m"),
    "cabinet": ("خزانة", "خزانتان", "خزائن", "f"),
    "wall": ("حائط", "حائطان", "جدران", "m"),
    "potted plant": ("نبتة", "نبتتان", "نبتات", "f"),
    "vase": ("مزهرية", "مزهريتان", "مزهريات", "f"),
    "apple": ("تفاحة", "تفاحتان", "تفاحات", "f"),
    "banana": ("موزة", "موزتان", "موزات", "f"),
    "orange": ("برتقالة", "برتقالتان", "برتقالات", "f"),
    "spoon": ("ملعقة", "ملعقتان", "ملاعق", "f"),
    "fork": ("شوكة", "شوكتان", "شوك", "f"),
    "knife": ("سكين", "سكينان", "سكاكين", "m"),
    "pillar": ("عمود", "عمودان", "أعمدة", "m"),
    "pole": ("عمود", "عمودان", "أعمدة", "m"),
    "fan": ("مروحة", "مروحتان", "مراوح", "f"),
    "mirror": ("مرآة", "مرآتان", "مرايا", "f"),
    "curtain": ("ستارة", "ستارتان", "ستائر", "f"),
    "shoe": ("حذاء", "حذاءان", "أحذية", "m"),
    "trash can": ("سلة مهملات", "سلتا مهملات", "سلال مهملات", "f"),
    "umbrella": ("مظلة", "مظلتان", "مظلات", "f"),
    "toilet": ("مرحاض", "مرحاضان", "مراحيض", "m"),
    "sink": ("مغسلة", "مغسلتان", "مغاسل", "f"),
    "refrigerator": ("ثلاجة", "ثلاجتان", "ثلاجات", "f"),
    "oven": ("فرن", "فرنان", "أفران", "m"),
    "microwave": ("ميكروويف", "جهازا ميكروويف", "أجهزة ميكروويف", "m"),
    "stroller": ("عربة أطفال", "عربتا أطفال", "عربات أطفال", "f"),
    "wheelchair": ("كرسي متحرك", "كرسيان متحركان", "كراسٍ متحركة", "m"),
    "traffic light": ("إشارة مرور", "إشارتا مرور", "إشارات مرور", "f"),
    "teddy bear": ("دب محشو", "دبان محشوان", "دببة محشوة", "m"),
    "scissors": ("مقص", "مقصان", "مقصات", "m"),
    "toothbrush": ("فرشاة أسنان", "فرشاتا أسنان", "فراشي أسنان", "f"),
}

# Number words keyed by the gender of the COUNTED noun (3-10 already have the
# opposite grammatical form): "ثلاثة كراسٍ" (m noun), "ثلاث طاولات" (f noun).
_FOR_MASCULINE_NOUN = {1: "واحد", 2: "اثنان", 3: "ثلاثة", 4: "أربعة", 5: "خمسة",
                       6: "ستة", 7: "سبعة", 8: "ثمانية", 9: "تسعة", 10: "عشرة"}
_FOR_FEMININE_NOUN = {1: "واحدة", 2: "اثنتان", 3: "ثلاث", 4: "أربع", 5: "خمس",
                      6: "ست", 7: "سبع", 8: "ثماني", 9: "تسع", 10: "عشر"}


def _forms(label: str, singular: str) -> tuple[str, str | None, str | None, str]:
    known = AR_FORMS.get(label)
    if known is not None:
        return known
    gender = "f" if singular.split()[0].endswith("ة") else "m"
    if " " in singular:
        return singular, None, None, gender
    dual = singular[:-1] + "تان" if singular.endswith("ة") else singular + "ان"
    return singular, dual, None, gender


def number_word(n: int, gender: str) -> str:
    """A standalone number agreeing with a noun of ``gender`` ("اثنان على اليسار")."""
    if 1 <= n <= 10:
        return (_FOR_FEMININE_NOUN if gender == "f" else _FOR_MASCULINE_NOUN)[n]
    return str(n)


def noun_gender(label: str, singular: str) -> str:
    return _forms(label, singular)[3]


def arabic_count(label: str, n: int, singular: str) -> str:
    """Nominative counted phrase for ``n`` objects of ``label``."""
    sing, dual, plural, gender = _forms(label, singular)
    if n == 1:
        return f"{sing} {'واحدة' if gender == 'f' else 'واحد'}"
    if n == 2 and dual:
        return dual
    if 3 <= n <= 10 and plural:
        return f"{number_word(n, gender)} {plural}"
    if n > 10 and plural and " " not in plural:
        definite = plural[:-1] + "ي" if plural.endswith("ٍ") else plural
        return f"{n} من ال{definite}"
    return f"{sing}، والعدد {n}"


def arabic_duration(seconds: int) -> str:
    """Genitive duration after "قبل": "لحظات", "ثانيتين", "٥ ثوانٍ", "دقيقتين", "١٢ دقيقة"."""
    if seconds <= 1:
        return "لحظات"
    if seconds < 120:
        return arabic_quantity(seconds, "ثانية", "ثانيتين", "ثوانٍ")
    minutes = seconds // 60
    return arabic_quantity(minutes, "دقيقة", "دقيقتين", "دقائق")


def arabic_window(seconds: int) -> str:
    """A time window after "آخر": "آخر ٥ دقائق", "آخر دقيقتين", "آخر دقيقة"."""
    if seconds < 120:
        return arabic_quantity(seconds, "ثانية", "ثانيتين", "ثوانٍ", one="ثانية")
    return arabic_quantity(seconds // 60, "دقيقة", "دقيقتين", "دقائق", one="دقيقة")


def arabic_quantity(n: int, singular: str, dual: str, plural: str, *, one: str | None = None) -> str:
    if n == 1:
        return one or f"{singular} واحدة"
    if n == 2:
        return dual
    if 3 <= n <= 10:
        return f"{n} {plural}"
    return f"{n} {singular}"
