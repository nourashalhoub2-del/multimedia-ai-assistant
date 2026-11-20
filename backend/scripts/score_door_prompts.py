"""Print closed-door prompt scores for local images; never stores image data."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image

from app.services.alerts.door import DoorPromptScorer
from app.services.vision.embeddings.openclip import OpenClipEmbeddingProvider


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("image_folder", type=Path)
    parser.add_argument("model_path")
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    provider = OpenClipEmbeddingProvider(args.model_path, device=args.device)
    scorer = DoorPromptScorer(provider)
    extensions = {".jpg", ".jpeg", ".png", ".webp"}
    for path in sorted(args.image_folder.iterdir()):
        if path.suffix.lower() not in extensions or not path.is_file():
            continue
        with Image.open(path) as source:
            image = source.convert("RGB")
            vector = provider.embed_rgb(image.tobytes(), *image.size)
        score = scorer.score(vector)
        print(
            f"{path.name}\tprobability={score.probability:.4f}"
            f"\tmargin={score.margin:.4f}"
            f"\tclosed={score.closed_similarity:.4f}"
            f"\tcompeting={score.competing_similarity:.4f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
