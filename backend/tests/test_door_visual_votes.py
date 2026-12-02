"""Two independent votes on generated geometry; no model/device accuracy claim."""
import logging
import math

import pytest
from PIL import Image

from app.config import Settings
from app.schemas.evidence import BoundingBox
from app.services.alerts.door import DoorPromptScorer, visual_door_vote


class MarginEncoder:
    def __init__(self, margin):
        self.margin = margin

    def embed_text(self, text):
        return [1., 0.] if "closed" in text or "shut" in text else [0., 1.]

    def embed_rgb(self, *args):
        # A unit vector with the requested closed-open cosine difference.
        a = (math.sqrt(2-self.margin**2)+self.margin)/2
        return [a, a-self.margin]


def fixture(opening=False, textured=False):
    image = Image.new("RGB", (96, 96), (220, 220, 210))
    if opening:
        image.paste((20, 20, 20), (48, 0, 86, 96))
        if textured:
            for y in range(0, 96, 8):
                image.paste((65, 55, 45), (48, y, 86, y+3))
    return image


@pytest.mark.parametrize("margin,opening,textured,state,visual", [
    (.04, False, False, "closed", 1),
    (-.04, True, False, "open", -1),
    (-.04, True, True, "open", -1),
    (.04, True, False, "unsure", -1),
    (-.04, False, False, "unsure", 1),
    (.02, False, False, "unsure", 1),
])
def test_independent_votes_and_numeric_debug(margin, opening, textured, state, visual, caplog):
    image = fixture(opening, textured)
    scorer = DoorPromptScorer(MarginEncoder(margin))
    with caplog.at_level(logging.DEBUG, logger="app.services.alerts.door"):
        result = scorer.classify_crop((image.tobytes(), *image.size),
            BoundingBox(x_min=0, y_min=0, x_max=1, y_max=1), "closed door")
    assert result.state == state
    assert result.margin == pytest.approx(margin)
    assert visual_door_vote(image, image)[0] == visual
    values = caplog.records[-1].message.split()[1:]
    assert len(values) == 6
    assert all(math.isfinite(float(value)) for value in values)
    assert float(values[2]) == pytest.approx(margin)


def test_configured_margin_and_adjacent_opening():
    image = fixture(True)
    box = BoundingBox(x_min=0, y_min=0, x_max=.5, y_max=1)
    scorer = DoorPromptScorer(MarginEncoder(-.04))
    result = scorer.classify_crop((image.tobytes(), *image.size), box, "door")
    assert result.state == "open"
    strict = DoorPromptScorer(MarginEncoder(.04), min_margin=.08)
    closed = fixture()
    assert strict.classify_crop((closed.tobytes(), *closed.size), box, "door").state == "unsure"
    assert Settings(_env_file=None).alert_door_state_min_margin == .03
    assert Settings(_env_file=None, ALERT_DOOR_STATE_MIN_MARGIN=.07).alert_door_state_min_margin == .07
