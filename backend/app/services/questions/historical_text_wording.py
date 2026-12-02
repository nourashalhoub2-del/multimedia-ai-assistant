"""Short deterministic wording; cited OCR remains separate and verbatim."""
import re

_ROOM = re.compile(r'(?:\broom(?=\b|[0-9٠-٩۰-۹])|الغرفة|الغرفه|غرفة|غرفه)\s*(?:(?:number|no\.?|رقم)\s*)?[:#]?\s*'
                   r'([0-9٠-٩۰-۹]+[A-Za-z]?)(?![\w?؟�]|\s+\d)', re.IGNORECASE)


def room_reading(text: str) -> str | None:
    match = _ROOM.search(text)
    # Keep the complete original identifier; do not repair OCR lookalike digits.
    return match.group(0).strip() if match else None


def relative_time(age: float, ar: bool) -> str:
    seconds = max(1, round(age))
    if ar:
        from app.services.grounding.arabic import arabic_quantity

        if seconds < 60:
            return 'قبل لحظات' if seconds <= 1 else f'قبل نحو {arabic_quantity(seconds, "ثانية", "ثانيتين", "ثوانٍ")}'
        minutes = max(1, round(seconds / 60))
        return f'قبل نحو {arabic_quantity(minutes, "دقيقة", "دقيقتين", "دقائق", one="دقيقة")}'
    if seconds < 60:
        return f'about {seconds} seconds ago'
    minutes = max(1, round(seconds / 60))
    return 'about a minute ago' if minutes == 1 else f'about {minutes} minutes ago'


def concise_answer(readings, *, target, room, ar, uncertain):
    """Readings are (verbatim text, capture age, individually reliable).

    Duplicate observations never add confidence. Reliability is supplied by
    the existing evidence checks, not inferred from repetition.
    """
    if room and any(room_reading(text) for text, _, _ in readings):
        readings = [item for item in readings if room_reading(item[0])]
    unique = {}
    for text, age, reliable in readings:
        spoken = room_reading(text) or text.strip()
        key = ' '.join(spoken.casefold().split())
        prior = unique.get(key)
        if prior is None or (reliable, -age) > (prior[2], -prior[1]):
            unique[key] = (spoken, age, reliable)
    ranked = sorted(unique.values(), key=lambda item: (not item[2], item[1]))
    if target:
        if uncertain:
            return (f'ربما قرأت “{target}” سابقاً، لكن لا أستطيع تأكيد ذلك.' if ar else
                    f'I may have read “{target}” earlier, but I cannot confirm it.')
        return f'نعم، قرأت “{target}” سابقاً.' if ar else f'Yes, I read “{target}” earlier.'
    selected, used = [], 0
    for text, age, reliable in ranked:
        if not any(char.isalnum() for char in text) or len(text) > 80 or len(text) + used > 140:
            continue  # Complete readings only; never trim a word or number.
        selected.append((text, age))
        used += len(text)
        if len(selected) == 3:
            break
    if not selected:
        return ('القراءة السابقة طويلة؛ راجع النص المرفق، وقد تكون القراءة غير مؤكدة.' if ar else
                'The earlier reading is long; see the cited text, which may be uncertain.')
    words = (' و' if ar else ' and ').join(f'“{text}”' for text, _ in selected)
    when = relative_time(min(age for _, age in selected), ar)
    if uncertain:
        caution = ('لا أستطيع تأكيد رقم الغرفة.' if room else 'لا أستطيع تأكيد الكلمات أو الأرقام.') if ar else (
            'I cannot confirm the room number.' if room else 'I cannot confirm the words or numbers.')
        return (f'ربما قرأت {words} سابقاً؛ أحدث قراءة كانت {when}. {caution}' if ar else
                f'I may have read {words} earlier; the latest reading was {when}. {caution}')
    return (f'قرأت {words} سابقاً؛ أحدث قراءة كانت {when}.' if ar else
            f'I read {words} earlier; the latest reading was {when}.')
