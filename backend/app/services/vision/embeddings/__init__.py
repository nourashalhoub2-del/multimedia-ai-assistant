"""Image embedding providers (OpenCLIP ViT-B-32, 512-d). Optional; never auto-downloads."""

from app.services.vision.embeddings.factory import create_embedding_provider, validate_embedding_config
from app.services.vision.embeddings.protocol import EmbeddingProvider, EmbeddingUnavailable
from app.services.vision.embeddings.validation import (
    InvalidEmbeddingVector,
    format_pgvector,
    validate_embedding_vector,
)

__all__ = [
    "EmbeddingProvider",
    "EmbeddingUnavailable",
    "InvalidEmbeddingVector",
    "create_embedding_provider",
    "format_pgvector",
    "validate_embedding_config",
    "validate_embedding_vector",
]
