# Real vision baseline — 2026-11-18

> **CPU, not tuned.** Real providers and real model weights were used. Missing stages are explicitly marked NOT RUN; no result is fabricated.

Command: `python -m benchmarks.run --providers real --stages detection,ocr,embedding --dataset fixtures/real`  
Raw JSON: `real-vision-baseline-2026-11-18.json`

## Hardware and run

| Field | Value |
|---|---|
| Timestamp (UTC) | 2026-11-18T10:14:46+00:00 |
| Git commit | `24f9419` |
| Dataset images | 30 |
| OS | Windows-11 |
| CPU | 12th Gen Intel(R) Core(TM) i7-1255U |
| Logical CPUs | 12 |
| RAM | 23.7 GB |
| Python | 3.13.12 (AMD64) |
| Peak RSS (whole run) | 1649.8 MB |

## Models

| Stage | Provider | Model / version | Status |
|---|---|---|---|
| detection | yolo-onnx | yolo11n.onnx@8.3.237 | available |
| ocr | paddleocr | paddleocr-3.4.0:det+rec_ar; paddleocr-3.4.0:det+rec_en | available |
| embedding | openclip | openclip-ViT-B-32@ViT-B-32.pt | available |

### Local model assets

| Asset | File | Upstream revision | SHA-256 | Bytes |
|---|---|---|---|---:|
| YOLO11n ONNX | yolo11n.onnx | Ultralytics assets v8.3.0 | `634279b40c07c6391472c51ad45b81ebc48706a9a1fe72dd3396322acd0c053b` | 10930182 |
| OpenAI ViT-B/32 | ViT-B-32.pt | OpenAI 40d365715913c9da | `40d365715913c9da98579312b702a82c18be219cc2a73407c4526f58eba950af` | 353976522 |
| PP-OCRv5_mobile_det | inference.pdiparams | HF 0d63e78e2b680928 | `afa1820cb16c1fd0dad589d0f8b389139061c1ef6d68019685fd07be997dda5b` | 4692937 |
| en_PP-OCRv5_mobile_rec | inference.pdiparams | HF 267c36e24c331595 | `3ec8a97ed6cefe8568d3e2ee90bb193299b566a7661aa4fd52d224b96b59f66b` | 7772315 |
| arabic_PP-OCRv5_mobile_rec | inference.pdiparams | HF 33d91636a65dca87 | `4b4271fd1dd89a40b2056e1a42e58de7c0df2fdcf1a97ca9a8916d7ec45f9143` | 7922839 |
| PP-LCNet_x1_0_textline_ori | inference.pdiparams | HF cd237a44b0e359d4 | `0de2bcf996cf553e2b848dd7b1769dafffc6917b1ccdf55c1d8efe7909fbf743` | 6743918 |

## Speed

Stage inference only; preprocessing decode and provider construction/warm-up are excluded. Peak RSS is the cumulative process high-water mark after each stage.

| Stage | Provider | Status | n | p50 ms | p95 ms | max ms | Peak RSS MB |
|---|---|---|---:|---:|---:|---:|---:|
| detection | yolo-onnx | RUN | 30 | 55.01 | 58.63 | 60.06 | 561.5 |
| ocr | paddleocr | RUN | 15 | 953.72 | 1428.16 | 1610.13 | 745.2 |
| embedding | openclip | RUN | 30 | 120.34 | 126.53 | 136.35 | 1649.8 |

## Detection quality

Configured confidence threshold: **0.35**.

| Label | TP | FP | FN | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| airplane | 0 | 2 | 0 | 0.000 | — |
| bottle | 4 | 0 | 1 | 1.000 | 0.800 |
| chair | 5 | 0 | 0 | 1.000 | 1.000 |
| clock | 0 | 1 | 0 | 0.000 | — |
| cup | 5 | 0 | 0 | 1.000 | 1.000 |
| dining table | 0 | 6 | 0 | 0.000 | — |
| door | 0 | 0 | 5 | — | 0.000 |
| laptop | 5 | 0 | 0 | 1.000 | 1.000 |

## OCR quality

CER is character error rate (lower is better). The preprocessing comparison isolates the production EXIF-orientation and resize plan; it is not a claim of contrast or deblurring enhancement.

| Language | Status | CER | Degraded CER with | Degraded CER without | Improvement |
|---|---|---:|---:|---:|---:|
| en | RUN | 0.0333 | 0.0417 | 0.0417 | 0.0000 |
| ar | RUN | 0.2000 | 0.2500 | 0.3542 | 0.1042 |

## Embedding search quality

OpenCLIP cold start / first load: **4125.67 ms** (excluded from steady-state speed).

| Direction | Queries | Recall@1 | Recall@5 | MRR |
|---|---:|---:|---:|---:|
| text → image | 6 | 0.8333 | 0.8333 | 0.8611 |
| image → image | 6 | 1.0000 | 1.0000 | 1.0000 |

## Caveats

- CPU, not tuned: one process, no concurrent load, and no throughput claim.
- The 30-image set is deliberately small and synthetic/self-made; it contains no people or faces.
- Detection uses image-level label presence, not bounding-box IoU, because the fixture labels are class-level.
- Embedding relevance is scene-group relevance across clean and degraded variants.
- OCR preprocessing measures the production orientation/resize plan, not unimplemented enhancement algorithms.
