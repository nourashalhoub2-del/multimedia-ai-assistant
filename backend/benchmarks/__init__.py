"""ViewSense measurement harness (Tasks 63 and 64).

Run from ``backend/``::

    python -m benchmarks.run --providers mock --out ../docs/results/
    python -m benchmarks.run --providers real --out ../docs/results/

``mock`` uses deterministic stand-ins and measures harness/pipeline overhead
only. ``real`` uses whatever providers the existing env flags configure
(VISION_DETECTOR, VISION_OCR, EMBEDDING_PROVIDER, VLM_PROVIDER, STT_PROVIDER,
TTS_PROVIDER); anything not configured or whose local files are missing is
reported as NOT RUN, never substituted with a mock.
"""
