"""Embedding provider factory and configuration validation."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings
from app.services.vision.embeddings.openclip import OPENCLIP_DIMENSIONS, OpenClipEmbeddingProvider
from app.services.vision.embeddings.protocol import EmbeddingProvider, EmbeddingUnavailable


def validate_embedding_config(settings: Settings) -> list[str]:
    """Return human-readable configuration problems (empty if OK)."""
    provider = settings.embedding_provider.strip().lower()
    if provider == "none":
        return []
    if provider != "openclip":
        return [f"EMBEDDING_PROVIDER={settings.embedding_provider!r} is not supported."]
    path = settings.embedding_model_path.strip()
    if not path:
        return ["EMBEDDING_MODEL_PATH is required when EMBEDDING_PROVIDER=openclip."]
    resolved = Path(path).expanduser()
    if not resolved.is_absolute():
        return ["EMBEDDING_MODEL_PATH must be an absolute local path (nothing is downloaded)."]
    if not resolved.is_file() and not resolved.is_dir():
        return [f"EMBEDDING_MODEL_PATH does not exist: {resolved}"]
    if settings.embedding_dimensions != OPENCLIP_DIMENSIONS:
        return [
            f"EMBEDDING_DIMENSIONS must be {OPENCLIP_DIMENSIONS} for OpenCLIP ViT-B-32."
        ]
    if settings.openclip_model_arch.strip() != "ViT-B-32":
        return ["OPENCLIP_MODEL_ARCH must be ViT-B-32 for the supported OpenCLIP integration."]
    return []


def create_embedding_provider(settings: Settings) -> EmbeddingProvider | None:
    problems = validate_embedding_config(settings)
    if settings.embedding_provider.strip().lower() == "none":
        return None
    if problems:
        raise EmbeddingUnavailable("; ".join(problems))
    return OpenClipEmbeddingProvider(
        settings.embedding_model_path.strip(),
        model_arch=settings.openclip_model_arch,
        device=settings.embedding_device,
    )
