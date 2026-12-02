"""Speech pipeline (STT -> grounded question -> TTS). Library-level only.

No HTTP route accepts audio yet and the mobile app has no microphone
permission: audio ingestion stays disabled until microphone consent, retention
and the speech models are approved. Real adapters (faster-whisper, Piper) are
lazy and NOT VERIFIED here (not installed; no model weights in the repo).
"""
