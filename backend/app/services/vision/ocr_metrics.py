"""OCR quality helpers (character error rate). No inference here."""

from __future__ import annotations


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
  # Two-row DP; strings are short (sign/sentence fixtures).
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        cur = [i]
        for j, cb in enumerate(b, start=1):
            ins = cur[j - 1] + 1
            delete = prev[j] + 1
            sub = prev[j - 1] + (0 if ca == cb else 1)
            cur.append(min(ins, delete, sub))
        prev = cur
    return prev[-1]


def normalize_for_cer(text: str) -> str:
    """Collapse whitespace and uppercase Latin letters for comparable CER."""
    return " ".join(text.strip().upper().split())


def character_error_rate(*, reference: str, hypothesis: str) -> float:
    """CER = edit_distance(ref, hyp) / max(len(ref), 1). Both sides normalized."""
    ref = normalize_for_cer(reference)
    hyp = normalize_for_cer(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    return _levenshtein(ref, hyp) / len(ref)


def ocr_lines_to_text(lines: list, *, joiner: str = " ") -> str:
    """Concatenate ``OcrLine``-like objects' ``text`` fields in order."""
    parts = [str(getattr(line, "text", line)).strip() for line in lines]
    return joiner.join(p for p in parts if p)
