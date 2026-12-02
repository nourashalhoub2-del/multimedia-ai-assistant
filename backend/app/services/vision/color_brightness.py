"""Deterministic colour and luminance analysis for an ephemeral RGB frame."""

from __future__ import annotations

import colorsys
from collections import Counter
from dataclasses import dataclass


@dataclass(frozen=True)
class SceneAppearance:
    primary_color: str
    secondary_color: str | None
    brightness: str
    primary_fraction: float
    secondary_fraction: float

    @property
    def mixed(self) -> bool:
        return self.secondary_color is not None


def _color_name(red: int, green: int, blue: int) -> str:
    r, g, b = red / 255.0, green / 255.0, blue / 255.0
    hue, saturation, value = colorsys.rgb_to_hsv(r, g, b)
    degrees = hue * 360.0
    if value < 0.18:
        return "black"
    if saturation < 0.12 and value > 0.82:
        return "white"
    if saturation < 0.20:
        return "grey"
    if 15 <= degrees < 50 and value < 0.62:
        return "brown"
    if (degrees >= 330 or degrees < 15) and saturation < 0.55 and value > 0.65:
        return "pink"
    if degrees < 15 or degrees >= 345:
        return "red"
    if degrees < 45:
        return "orange"
    if degrees < 70:
        return "yellow"
    if degrees < 165:
        return "green"
    if degrees < 260:
        return "blue"
    if degrees < 315:
        return "purple"
    return "pink"


def analyze_central_region(rgb: bytes, width: int, height: int) -> SceneAppearance:
    """Classify the central 50% of an RGB image without retaining pixels."""
    if width < 1 or height < 1 or len(rgb) != width * height * 3:
        raise ValueError("invalid RGB image")
    x0, x1 = width // 4, max(width // 4 + 1, (width * 3) // 4)
    y0, y1 = height // 4, max(height // 4 + 1, (height * 3) // 4)
    step = max(1, min(x1 - x0, y1 - y0) // 96)
    colors: Counter[str] = Counter()
    luminance = 0.0
    samples = 0
    for y in range(y0, min(y1, height), step):
        for x in range(x0, min(x1, width), step):
            offset = (y * width + x) * 3
            red, green, blue = rgb[offset], rgb[offset + 1], rgb[offset + 2]
            colors[_color_name(red, green, blue)] += 1
            luminance += (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255.0
            samples += 1
    ranked = colors.most_common(2)
    mean = luminance / samples
    brightness = "very dark" if mean < 0.12 else "dark" if mean < 0.32 else "normal" if mean < 0.75 else "bright"
    primary, primary_count = ranked[0]
    secondary = None
    secondary_fraction = 0.0
    if len(ranked) > 1:
        candidate, count = ranked[1]
        secondary_fraction = count / samples
        if secondary_fraction >= 0.20:
            secondary = candidate
    return SceneAppearance(
        primary_color=primary,
        secondary_color=secondary,
        brightness=brightness,
        primary_fraction=primary_count / samples,
        secondary_fraction=secondary_fraction,
    )


def describe_appearance(appearance: SceneAppearance, question: str) -> str:
    q = question.casefold()
    asks_color = any(word in q for word in ("colour", "color", "لون"))
    asks_light = any(word in q for word in ("dark", "bright", "light", "مظلم", "معتم", "ساطع", "إضاءة"))
    if asks_light and not asks_color:
        return f"The brightness is {appearance.brightness}."
    if appearance.secondary_color is not None:
        color = f"Mostly {appearance.primary_color}, with some {appearance.secondary_color}."
    else:
        color = f"The centre is {appearance.primary_color}."
    return color if not asks_light else f"{color} The brightness is {appearance.brightness}."
