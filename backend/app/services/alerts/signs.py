"""Bounded keyword matching; returns canonical keywords, never arbitrary OCR."""
import re
import unicodedata

_ARABIC_MARKS = re.compile(r"[\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_TOKENS = re.compile(r"[^\W_]+", re.UNICODE)


def normalized_sign(value: str) -> str:
    value = _ARABIC_MARKS.sub("", unicodedata.normalize("NFKC", value).casefold())
    return " ".join(_TOKENS.findall(value))


def _one_edit(left: str, right: str) -> bool:
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        return sum(a != b for a, b in zip(left, right)) <= 1
    short, long = sorted((left, right), key=len)
    index = 0
    while index < len(short) and short[index] == long[index]:
        index += 1
    return short[index:] == long[index + 1:]


def sign_matches(text: str, keyword: str) -> bool:
    tokens, words = normalized_sign(text).split(), normalized_sign(keyword).split()
    if not words:
        return False
    for start in range(len(tokens) - len(words) + 1):
        edits = 0
        for token, word in zip(tokens[start:start + len(words)], words):
            if token == word:
                continue
            # Short words and Arabic words use exact normalized token matching.
            if not (word.isascii() and word.isalpha() and len(word) >= 4 and _one_edit(token, word)):
                break
            edits += 1
            if edits > 1:
                break
        else:
            return True
    return False
