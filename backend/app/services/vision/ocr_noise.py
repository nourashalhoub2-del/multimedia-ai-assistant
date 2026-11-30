"""Presentation/event filtering only: retain full OCR for explicit reads."""
import unicodedata


def incidental_ocr_noise(text: str) -> bool:
    text = unicodedata.normalize("NFKC", text).strip()
    return len(text) == 1 and unicodedata.category(text)[0] in {"N", "P", "S"}
