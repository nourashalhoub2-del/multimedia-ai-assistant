"""Embedding provider contract (capability 6 / 10 / 11 preprocessing)."""

from __future__ import annotations

from typing import Protocol

from app.services.vision.preprocessing import DecodedImage


class EmbeddingUnavailable(RuntimeError):
    """Raised when embeddings are configured but cannot run."""


class EmbeddingProvider(Protocol):
    """Produces a fixed-length CLIP embedding from a decoded RGB raster."""

    name: str
    dimensions: int
    model_version: str

    def embed_rgb(self, rgb: bytes, width: int, height: int) -> list[float]:
        """Return ``dimensions`` floats in [-1, 1] (L2-normalised when possible)."""
        ...

    def embed_decoded(self, decoded: DecodedImage) -> list[float]:
        return self.embed_rgb(decoded.rgb, decoded.width, decoded.height)
