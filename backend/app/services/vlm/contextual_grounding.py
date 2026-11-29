"""Small, fully parsed visual claims; never free-form scene interpretation.

Relations are two-dimensional image coordinates. Colour describes only the
dominant colour of a conservative inner object-box region, not material or
identity. Pixels and derived claims live only for the duration of a request.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from app.services.grounding.spatial import image_neighbors
from app.services.vlm.smol_vlm_grounding import verify_answer

COLORS = ("red", "orange", "yellow", "green", "blue", "purple", "black", "white", "grey")
_COLOR = "|".join(COLORS)


@dataclass
class VisualClaims:
    colors: dict[str, str] = field(default_factory=dict)
    relations: set[tuple[str, str, str]] = field(default_factory=set)

    def prompt_facts(self) -> list[str]:
        return ([f"{label}: {color} inner box region" for label, color in sorted(self.colors.items())]
                + [f"{a} {relation} {b} in the image" for a, relation, b in sorted(self.relations)])[:12]


def _region_color(rgb, width, height, detection, detections):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None  # no colour claim without the existing local verifier

    if width < 1 or height < 1 or len(rgb) != width * height * 3:
        return None
    box = detection.bbox
    # Inset all edges by 25%; avoid edge/background pixels and tiny crops.
    dx, dy = box.x_max-box.x_min, box.y_max-box.y_min
    x0, x1 = int((box.x_min+.25*dx)*width), int((box.x_max-.25*dx)*width)
    y0, y1 = int((box.y_min+.25*dy)*height), int((box.y_max-.25*dy)*height)
    if x1-x0 < 8 or y1-y0 < 8:
        return None
    # A second detection crossing the sampled region makes attribution ambiguous.
    for other in detections:
        if other is detection:
            continue
        b = other.bbox
        if min(x1/width, b.x_max) > max(x0/width, b.x_min) and min(y1/height, b.y_max) > max(y0/height, b.y_min):
            return None
    pixels = np.frombuffer(rgb, dtype=np.uint8).reshape(height, width, 3)[y0:y1, x0:x1]
    hsv = cv2.cvtColor(pixels, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    masks = {
        "black": v <= 35, "white": (s <= 20) & (v >= 225),
        "grey": (s <= 20) & (v >= 70) & (v <= 190),
    }
    chromatic = (s >= 100) & (v >= 80) & (v <= 245)
    # Deliberate gaps near colour boundaries; ambiguity abstains.
    for name, lo, hi in [("orange", 12, 20), ("yellow", 25, 32), ("green", 40, 80),
                          ("blue", 100, 125), ("purple", 135, 150)]:
        masks[name] = chromatic & (h >= lo) & (h <= hi)
    masks["red"] = chromatic & ((h <= 5) | (h >= 175))
    for name, mask in masks.items():
        # Require agreement in every quadrant, not just a large background patch.
        mid_y, mid_x = mask.shape[0]//2, mask.shape[1]//2
        quadrants = (mask[:mid_y, :mid_x], mask[:mid_y, mid_x:],
                     mask[mid_y:, :mid_x], mask[mid_y:, mid_x:])
        if all(float(part.mean()) >= .90 for part in quadrants):
            return name
    return None


def build_visual_claims(frame, *, rgb=None, width=0, height=0, min_confidence=.70):
    claims = VisualClaims()
    if frame.quality_issues or frame.detection_status != "ok":
        return claims
    counts = Counter(d.label for d in frame.detections)
    unique = [d for d in frame.detections if d.confidence >= min_confidence and counts[d.label] == 1]
    for a in unique:
        if rgb is not None:
            color = _region_color(rgb, width, height, a, frame.detections)
            if color:
                claims.colors[a.label] = color
        for b in unique:
            if a is b:
                continue
            x, y = a.bbox, b.bbox
            if x.x_max + .02 <= y.x_min:
                claims.relations.add((a.label, "left of", b.label))
            if x.x_min >= y.x_max + .02:
                claims.relations.add((a.label, "right of", b.label))
            if x.y_max + .02 <= y.y_min:
                claims.relations.add((a.label, "above", b.label))
            if x.y_min >= y.y_max + .02:
                claims.relations.add((a.label, "below", b.label))
            if b in image_neighbors(frame, a.label, min_confidence=min_confidence):
                claims.relations.add((a.label, "beside", b.label))
    return claims


def verify_contextual_description(answer, selection, policy, claims=None):
    """Parse the ENTIRE output. Unknown verbs/adjectives/negation never pass.

    Model wording is preserved only after every noun, colour binding and spatial
    predicate has support on the single selected capture. No synonym guessing.
    """
    rejected = verify_answer(answer, selection, target=None, language="en", policy=policy)
    if rejected:
        return rejected
    if len(answer) > 300 or re.search(r"[^a-zA-Z\s.,!?-]", answer):
        return "unsupported_description_claim"
    frame = selection.current[0]
    claims = claims or VisualClaims()
    counts = Counter(d.label for d in frame.detections)
    reliable = {d.label for d in frame.detections if d.confidence >= policy.min_confidence}
    aliases = {label: label for label in reliable}
    if "dining table" in reliable:
        aliases.setdefault("table", "dining table")
    labels = "|".join(re.escape(label) for label in sorted(aliases, key=len, reverse=True))
    if not labels:
        return "unsupported_description_claim"
    noun = rf"(?:(?:a|an|the) )?(?:(?P<color>{_COLOR}) )?(?P<label>{labels})"

    def subject(text):
        match = re.fullmatch(noun, text)
        if not match:
            return None
        label = aliases[match['label']]
        if counts[label] != 1:  # no ambiguous singular reference
            return None
        if match['color'] and claims.colors.get(label) != match['color']:
            return None
        return label

    text = " ".join(answer.lower().split()).rstrip(".!?")
    scoped = bool(re.search(r"\b(?:in (?:this|the) (?:image|picture|photo)|camera image)\b", text))
    text = re.sub(r"^(?:in (?:this|the) (?:image|picture|photo),? |(?:this|the) (?:image|picture|photo) (?:shows|contains) )", "", text)
    text = re.sub(r" (?:in (?:this|the) (?:image|picture|photo))$", "", text)
    clauses = re.split(r"\s+and\s+|,\s*|\.\s+", text)
    if not 1 <= len(clauses) <= 4:
        return "unsupported_description_claim"
    for clause in clauses:
        clause = re.sub(r"^(?:there (?:is|are)|i (?:can )?see) ", "", clause)
        if subject(clause):
            continue
        color = re.fullmatch(rf"(.+?) (?:is|appears) ({_COLOR})", clause)
        if color:
            label = subject(color[1])
            if label and claims.colors.get(label) == color[2]:
                continue
        relation = re.fullmatch(r"(.+?) (?:is |appears |)(?:to the )?(left of|right of|above|below|beside|next to) (.+)", clause)
        if relation and scoped:
            a, b = subject(relation[1]), subject(relation[3])
            predicate = "beside" if relation[2] == "next to" else relation[2]
            if a and b and (a, predicate, b) in claims.relations:
                continue
        return "unsupported_description_claim"
    return None


def verified_enrichment(answer, selection, policy, claims):
    """Keep complete independent sentences verbatim; never repair a clause.

    No pronoun resolution, inherited scope, adjective deletion or conversion of
    a rejected relation into object presence. Mere repeated labels add no value.
    Whole-output verification remains the criterion for full acceptance.
    """
    if len(answer) > 300:
        return None
    kept = []
    for match in re.finditer(r"[^.!?]+[.!?]", answer):
        sentence = match.group().strip()
        if verify_contextual_description(sentence, selection, policy, claims) is not None:
            continue
        text = sentence.lower()
        useful = (any(re.search(r"\b" + re.escape(color) + r"\b", text)
                      for color in claims.colors.values())
                  or any(re.search(r"\b" + re.escape(relation) + r"\b", text)
                         for _, relation, _ in claims.relations))
        if useful and sentence not in kept:
            kept.append(sentence)
    return " ".join(kept) or None
