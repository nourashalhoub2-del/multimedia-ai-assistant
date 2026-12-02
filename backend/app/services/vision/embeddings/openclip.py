"""OpenCLIP ViT-B-32 embedding provider (local weights only)."""

from __future__ import annotations

import logging
from pathlib import Path

from app.services.vision.embeddings.protocol import EmbeddingProvider

logger = logging.getLogger(__name__)

OPENCLIP_DIMENSIONS = 512


from app.services.vision.embeddings.protocol import EmbeddingUnavailable


class OpenClipEmbeddingProvider:
    """Lazy-load OpenCLIP ViT-B-32 from a local checkpoint (no hub download)."""

    name = "openclip"
    dimensions = OPENCLIP_DIMENSIONS

    def __init__(self, model_path: str, *, model_arch: str = "ViT-B-32", device: str = "cpu") -> None:
        arch = model_arch.strip()
        if arch != "ViT-B-32":
            raise EmbeddingUnavailable(
                f"Only OpenCLIP ViT-B-32 ({OPENCLIP_DIMENSIONS}-d) is supported; got arch={arch!r}"
            )
        path = Path(model_path).expanduser().resolve()
        if not path.exists():
            raise EmbeddingUnavailable(f"EMBEDDING_MODEL_PATH does not exist: {path}")
        self._model_path = path
        self._model_arch = arch
        self._device = device
        self._model = None
        self._preprocess = None
        self._model_version = f"openclip-{arch}@{path.name}"

    @property
    def model_version(self) -> str:
        return self._model_version

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        try:
            import open_clip  # type: ignore[import-untyped]
            import torch
        except ImportError as exc:
            raise EmbeddingUnavailable(
                "OpenCLIP requires optional packages `open-clip-torch` and `torch`."
            ) from exc
        path = self._model_path
        model, _, preprocess = open_clip.create_model_and_transforms(
            self._model_arch, pretrained=None, device=self._device
        )
        checkpoint_path = path if path.is_file() else path / "open_clip_pytorch_model.bin"
        if not checkpoint_path.is_file():
            raise EmbeddingUnavailable(f"OpenCLIP checkpoint not found: {checkpoint_path}")
        # ``open_clip.load_checkpoint`` supports both plain state dictionaries
        # and the official OpenAI TorchScript ``ViT-B-32.pt`` archive.  Calling
        # ``torch.load(..., weights_only=True)`` directly rejects the latter.
        try:
            open_clip.load_checkpoint(model, str(checkpoint_path))
        except RuntimeError as exc:
            # PyTorch >=2.6 defaults ``torch.load`` to ``weights_only=True``;
            # OpenCLIP 2.26 therefore rejects the official OpenAI TorchScript
            # archive before it can extract its state dict.  Limit the fallback
            # to that exact failure and keep every other load error fail-closed.
            if "TorchScript archives" not in str(exc) or "weights_only" not in str(exc):
                raise
            scripted = torch.jit.load(str(checkpoint_path), map_location=self._device)
            state = scripted.state_dict()
            for metadata_key in ("input_resolution", "context_length", "vocab_size"):
                state.pop(metadata_key, None)
            model.load_state_dict(state)
        model.eval()
        self._model = model
        self._preprocess = preprocess
        logger.info("OpenCLIP model loaded from local path (device=%s)", self._device)

    def embed_rgb(self, rgb: bytes, width: int, height: int) -> list[float]:
        if width <= 0 or height <= 0:
            raise ValueError("width and height must be positive")
        expected = width * height * 3
        if len(rgb) != expected:
            raise ValueError("rgb byte length does not match width*height*3")
        self._ensure_loaded()
        try:
            from PIL import Image
            import torch
        except ImportError as exc:
            raise EmbeddingUnavailable("Pillow and torch are required for OpenCLIP.") from exc
        image = Image.frombytes("RGB", (width, height), rgb)
        assert self._preprocess is not None and self._model is not None
        tensor = self._preprocess(image).unsqueeze(0).to(self._device)
        with torch.no_grad():
            features = self._model.encode_image(tensor)
            features = features / features.norm(dim=-1, keepdim=True)
        vector = features.squeeze(0).tolist()
        if len(vector) != OPENCLIP_DIMENSIONS:
            raise EmbeddingUnavailable(
                f"Expected {OPENCLIP_DIMENSIONS}-d embedding, got {len(vector)}."
            )
        from app.services.vision.embeddings.validation import validate_embedding_vector

        return validate_embedding_vector([float(x) for x in vector], dimensions=OPENCLIP_DIMENSIONS)

    def embed_text(self, text: str) -> list[float]:
        """Encode a text query in the same space as the local image embeddings."""
        if not text.strip():
            raise ValueError("text must not be blank")
        self._ensure_loaded()
        import open_clip
        import torch

        from app.services.vision.embeddings.validation import validate_embedding_vector

        assert self._model is not None
        tokens = open_clip.tokenize(text).to(self._device)
        with torch.no_grad():
            features = self._model.encode_text(tokens, normalize=True)
        return validate_embedding_vector(features.squeeze(0).tolist(), dimensions=self.dimensions)

    def close(self) -> None:
        self._model = None
        self._preprocess = None
