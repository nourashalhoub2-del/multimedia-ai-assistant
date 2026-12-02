"""Local face localization and destructive blur; no identity features or files."""
from __future__ import annotations

import threading
from pathlib import Path

MAX_JPEG_BYTES = 200_000


class LocalImageAnonymizer:
    """Lazy bundled OpenCV cascades. Missing/invalid assets fail closed."""

    def __init__(self):
        self._detectors = None
        self._lock = threading.Lock()

    def _faces(self, gray):
        import cv2

        if self._detectors is None:
            root = Path(cv2.data.haarcascades)
            self._detectors = [cv2.CascadeClassifier(str(root / name)) for name in
                               ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml")]
        if any(d.empty() for d in self._detectors):
            raise RuntimeError("Local face detector unavailable")
        faces = []
        for detector in self._detectors:
            faces.extend(detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4,
                                                   minSize=(20, 20)))
        width = gray.shape[1]
        for x, y, w, h in self._detectors[1].detectMultiScale(
                cv2.flip(gray, 1), scaleFactor=1.1, minNeighbors=4, minSize=(20, 20)):
            faces.append((width - x - w, y, w, h))
        distinct = []
        for face in sorted(faces, key=lambda box: int(box[2])*int(box[3]), reverse=True):
            x, y, w, h = map(int, face)
            # The frontal/profile passes can localize the same face twice.
            # One face must never satisfy two overlapping person detections.
            if any(max(0, min(x+w, a+c)-max(x, a)) * max(0, min(y+h, b+d)-max(y, b))
                   > .3 * min(w*h, c*d) for a, b, c, d in distinct):
                continue
            distinct.append((x, y, w, h))
        return distinct

    def anonymize(self, evidence, preview) -> bytes | None:
        import cv2
        import numpy as np

        rgb, width, height = preview
        p = evidence.provenance
        if (p is None or p.quality_issues or p.detection.status != "ok"
                or (width, height) != (p.processed_width, p.processed_height)
                or not 16 <= width <= 1280 or not 16 <= height <= 1280
                or len(rgb) != width * height * 3):
            return None
        if not (any(d.confidence >= .35 for d in evidence.detections)
                or any(line.text.strip() for line in evidence.ocr_lines)):
            return None
        pixels = np.frombuffer(rgb, dtype=np.uint8).reshape(height, width, 3).copy()
        scale = min(1.0, 640 / max(width, height))
        if scale < 1:
            pixels = cv2.resize(pixels, (round(width * scale), round(height * scale)),
                                interpolation=cv2.INTER_AREA)
        h, w = pixels.shape[:2]
        gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
        if gray.mean() < 25 or gray.std() < 5:
            return None  # independently reject dark/empty pixels
        with self._lock:
            faces = self._faces(gray)
        # Each detected person needs a separately localized face in its box.
        # No face, occlusion, back-facing people or ambiguous overlap => skip.
        used = set()
        for person in (d for d in evidence.detections if d.label.lower() == "person"):
            b = person.bbox
            matches = [i for i, (x, y, fw, fh) in enumerate(faces)
                       if i not in used and b.x_min <= (x + fw/2)/w <= b.x_max
                       and b.y_min <= (y + fh/2)/h <= b.y_max]
            if not matches:
                return None
            used.add(matches[0])
        for x, y, fw, fh in faces:
            if fw <= 0 or fh <= 0 or x < 0 or y < 0 or x + fw > w or y + fh > h:
                return None
            # Generous padding plus severe pixel reduction and Gaussian blur.
            x0, y0 = max(0, int(x-fw*.35)), max(0, int(y-fh*.35))
            x1, y1 = min(w, int(x+fw*1.35)), min(h, int(y+fh*1.35))
            roi = pixels[y0:y1, x0:x1]
            tiny = cv2.resize(roi, (2, 2), interpolation=cv2.INTER_AREA)
            coarse = cv2.resize(tiny, (x1-x0, y1-y0), interpolation=cv2.INTER_NEAREST)
            pixels[y0:y1, x0:x1] = cv2.GaussianBlur(coarse, (0, 0), max(3, fw/4))
        # Encoding from pixels strips EXIF and other original file metadata.
        ok, encoded = cv2.imencode(".jpg", cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR),
                                   [cv2.IMWRITE_JPEG_QUALITY, 70])
        if not ok or not 0 < encoded.size <= MAX_JPEG_BYTES:
            return None
        return encoded.tobytes()
