# Image enhancement evaluation — 2026-11-21

Generated 2026-11-20T22:00:12+00:00 on Windows 11, Intel64 Family 6 Model 154 Stepping 4, GenuineIntel by `backend/benchmarks/enhancement_eval.py`.

Method: each committed **clean** fixture is darkened (brightness ×0.18, contrast ×0.6) and/or blurred
(Gaussian r=2.5) in memory. OCR and detection run on the degraded frame (`orig`) and on the copy
produced by `ImageEnhancer` (`enh`), which changes a frame only when quality flags it
(dark/low contrast → CLAHE+gamma, blurry → unsharp). No images are written.

- Detector: available — yolo-onnx
- OCR: available; engines per language: {'en': 'RUN', 'ar': 'RUN'}

## Summary by degradation

| Degradation | Frames | Enhanced (flagged) | OCR CER orig | OCR CER enh | OCR frames | Det. hits orig | Det. hits enh | Det. count orig | Det. count enh | Enhance ms | Det ms orig/enh | OCR ms orig/enh |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dark | 6 | 6 | 0.000 | 0.000 | 3 | 4/5 | 4/5 | 4 | 4 | 344 | 91/90 | 1342/1295 |
| blur | 6 | 6 | 0.222 | 0.000 | 3 | 4/5 | 4/5 | 4 | 4 | 105 | 106/96 | 1213/1256 |
| dark+blur | 6 | 6 | 0.000 | 0.139 | 3 | 3/5 | 4/5 | 3 | 4 | 360 | 93/92 | 1092/1246 |

CER: lower is better (0 = exact). Det. hits = expected labels found (image-level presence).
Det. count = all detections above threshold (more is not automatically better).

## Per frame

| Fixture | Degradation | Quality flags | Enhancement | CER orig → enh | Hits orig → enh | Count orig → enh |
|---|---|---|---|---|---|---|
| office_clean | dark | image_too_dark, image_blurry | clahe+gamma+unsharp | — | 1 → 1 / 2 | 1 → 1 |
| office_clean | blur | image_blurry | unsharp | — | 1 → 1 / 2 | 1 → 1 |
| office_clean | dark+blur | image_too_dark, image_blurry | clahe+gamma+unsharp | — | 1 → 1 / 2 | 1 → 1 |
| bottle_cup_clean | dark | image_blurry | clahe+gamma+unsharp | — | 2 → 2 / 2 | 2 → 2 |
| bottle_cup_clean | blur | image_blurry | unsharp | — | 2 → 2 / 2 | 2 → 2 |
| bottle_cup_clean | dark+blur | image_blurry | clahe+gamma+unsharp | — | 1 → 2 / 2 | 1 → 2 |
| laptop_clean | dark | image_too_dark, image_blurry | clahe+gamma+unsharp | — | 1 → 1 / 1 | 1 → 1 |
| laptop_clean | blur | image_blurry | unsharp | — | 1 → 1 / 1 | 1 → 1 |
| laptop_clean | dark+blur | image_too_dark, image_blurry | clahe+gamma+unsharp | — | 1 → 1 / 1 | 1 → 1 |
| exit_sign_clean | dark | image_too_dark, image_blurry | clahe+gamma+unsharp | 0.000 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| exit_sign_clean | blur | image_blurry | unsharp | 0.000 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| exit_sign_clean | dark+blur | image_too_dark, image_blurry | clahe+gamma+unsharp | 0.000 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| room_204_clean | dark | image_blurry | clahe+gamma+unsharp | 0.000 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| room_204_clean | blur | image_blurry | unsharp | 0.000 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| room_204_clean | dark+blur | image_blurry | clahe+gamma+unsharp | 0.000 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| arabic_exit_clean | dark | image_too_dark, image_blurry | clahe+gamma+unsharp | 0.000 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| arabic_exit_clean | blur | image_blurry | unsharp | 0.667 → 0.000 | 0 → 0 / 0 | 0 → 0 |
| arabic_exit_clean | dark+blur | image_too_dark, image_blurry | clahe+gamma+unsharp | 0.000 → 0.417 | 0 → 0 / 0 | 0 → 0 |

## Limits

- Synthetic degradations of a small self-made fixture set; real low-light camera noise and motion blur differ.
- Single run per frame; timings are indicative CPU numbers, not a latency guarantee.
- Enhancement changes only the copy used for OCR/detection; quality warnings are still reported to the user.
## Findings (this run)

- **Blur only:** unsharp removed the OCR errors (mean CER 0.222 → 0.000); detection unchanged (4/5).
- **Dark only:** no change; PaddleOCR and YOLO already handled these synthetic dark frames (CER 0.000, 4/5).
- **Dark + blur:** detection improved (3/5 → 4/5 expected labels) but OCR got **worse** (CER 0.000 → 0.139): CLAHE amplifies noise and halos around text.
- **Cost:** CLAHE+gamma ≈ 340–360 ms per 1280-px frame in pure numpy (unsharp ≈ 105 ms), on top of OCR ≈ 1.1–1.3 s.
- **Recommendation:** keep `IMAGE_ENHANCEMENT_ENABLED=false` by default. Next experiments: run OCR on the original frame when it is dark+blurry, and/or speed up CLAHE (smaller analysis copy or OpenCV, which would need approval as a new dependency).
