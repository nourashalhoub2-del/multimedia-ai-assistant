"""Optional local prototype hook. No discovery, download or persistence."""
from pathlib import Path
import math


def average_prototype(vectors):
    if not vectors or not vectors[0]:
        raise ValueError("calibration_samples_missing")
    dimension = len(vectors[0])
    unit = []
    for vector in vectors:
        norm = math.sqrt(sum(v*v for v in vector))
        if len(vector) != dimension or not math.isfinite(norm) or norm <= 0:
            raise ValueError("invalid_calibration_vector")
        unit.append([v/norm for v in vector])
    mean = [sum(v[index] for v in unit)/len(unit) for index in range(dimension)]
    norm = math.sqrt(sum(v*v for v in mean))
    if norm <= 0:
        raise ValueError("invalid_calibration_mean")
    return [v/norm for v in mean]


def load_prototypes(encoder, directory):
    from PIL import Image

    root = Path(directory).expanduser().resolve()
    repository = Path(__file__).resolve().parents[4]
    if root == repository or repository in root.parents:
        raise ValueError("calibration_directory_must_be_outside_repository")
    prototypes = []
    for state in ("closed", "open"):
        paths = sorted(p for p in (root/state).iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})[:32]
        vectors = []
        for path in paths:
            with Image.open(path) as image:
                image = image.convert("RGB")
                vectors.append(encoder.embed_rgb(image.tobytes(), image.width, image.height))
        prototypes.append(average_prototype(vectors))
    return tuple(prototypes)
