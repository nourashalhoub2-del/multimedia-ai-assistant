"""Round 2 (B5): decide open/closed more often without ever calling an open door closed.

Generated geometry and a margin-controlled fake encoder; no model accuracy claim.
"""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

import pytest
from PIL import Image

from app.schemas.evidence import BoundingBox, ObjectDetection
from app.schemas.vlm import EvidenceFrame, QuestionContext
from app.services.alerts.door import (
    CLOSED_MAX_OPENING,
    DoorAssessment,
    DoorPromptScorer,
    decide_door_state,
    visual_door_vote,
)
from app.services.grounding.door_answer import answer_door_state, door_view_is_blurry
from tests.test_door_visual_votes import MarginEncoder
from tests.test_proactive_alerts import Clock

FULL = BoundingBox(x_min=0, y_min=0, x_max=1, y_max=1)


def panelled_door(opening_width=0):
    """A real-looking door: panels/shading (not uniform) and optionally a dark gap."""
    image = Image.new("RGB", (96, 96), (200, 170, 130))
    for y in range(4, 96, 12):
        image.paste((150, 130, 100), (0, y, 96, y + 4))  # soft panel shading
    if opening_width:
        image.paste((15, 15, 15), (96 - opening_width, 0, 96, 96))  # tall dark gap
    return image


def classify(margin, image):
    return DoorPromptScorer(MarginEncoder(margin)).classify_crop((image.tobytes(), *image.size), FULL, "door")


# ----- vote combination ------------------------------------------------------------------

@pytest.mark.parametrize("margin, clip, visual, opening, expected", [
    (0.05, 1, 1, 0.0, ("closed", False, "votes_agree")),
    (-0.05, -1, -1, 0.3, ("open", False, "votes_agree")),
    (0.10, 1, -1, 0.3, ("unsure", False, "votes_opposite")),
    (-0.10, -1, 1, 0.0, ("unsure", False, "votes_opposite")),
    (0.10, 1, 0, 0.02, ("closed", True, "strong_clip_visual_abstains")),
    (-0.09, -1, 0, 0.05, ("open", True, "strong_clip_visual_abstains")),
    (0.10, 1, 0, CLOSED_MAX_OPENING, ("unsure", False, "closed_blocked_by_opening")),
    (0.05, 1, 0, 0.0, ("unsure", False, "votes_weak")),
    (0.01, 0, 1, 0.0, ("unsure", False, "votes_weak")),
    (0.01, 0, 0, 0.0, ("unsure", False, "votes_weak")),
])
def test_decide_door_state(margin, clip, visual, opening, expected) -> None:
    assert decide_door_state(margin, clip, visual, opening, 0.08) == expected


def test_fixture_preconditions() -> None:
    assert visual_door_vote(panelled_door(), panelled_door())[0] == 0  # pixel vote abstains
    vote, opening = visual_door_vote(panelled_door(14), panelled_door(14))
    assert vote == 0 and CLOSED_MAX_OPENING <= opening < 0.20  # partial gap, no -1 vote
    assert visual_door_vote(panelled_door(40), panelled_door(40))[0] == -1


@pytest.mark.parametrize("margin, state", [(0.10, "closed"), (-0.10, "open")])
def test_strong_clip_decides_when_pixel_vote_abstains(margin, state) -> None:
    result = classify(margin, panelled_door())
    assert result.state == state
    assert result.uncertain  # answered with "looks"


def test_weak_clip_and_abstaining_pixels_stay_unsure() -> None:
    assert classify(0.05, panelled_door()).state == "unsure"


@pytest.mark.parametrize("gap", [14, 40])
def test_never_closed_when_a_dark_gap_is_visible(gap) -> None:
    for margin in (0.05, 0.10, 0.30):
        assert classify(margin, panelled_door(gap)).state != "closed"


# ----- the spoken answer and the blur caveat ----------------------------------------------

def context_frames(clock, sharpness_values, issues=()):
    frames = []
    for i, sharpness in enumerate(sharpness_values):
        frames.append(EvidenceFrame(
            frame_id=uuid4(), captured_at=clock() - timedelta(seconds=i),
            detections=[ObjectDetection(label="door", confidence=0.4,
                                        bbox=BoundingBox(x_min=0.05, y_min=0.1, x_max=0.3, y_max=0.9))],
            detection_status="ok", quality_issues=list(issues), sharpness=sharpness,
        ))
    return frames


def ask(clock, frames, state="closed", language="en"):
    context = QuestionContext(session_id=uuid4(), question_text="Is the door open?", language=language,
                              evidence_frames=frames)
    return answer_door_state(context, clock(), lambda *_: DoorAssessment(state, True, 0.1)).answer_text


def test_strong_state_is_answered_with_looks() -> None:
    clock = Clock()
    assert ask(clock, context_frames(clock, [0.05])).startswith("The door looks closed.")
    assert ask(clock, context_frames(clock, [0.05]), state="open").startswith("The door looks open.")


@pytest.mark.parametrize("sharpness, blurry", [
    ([0.003, 0.05], False),   # newest frame soft, but a sharp one 1 s earlier
    ([0.012, 0.015], False),  # normal phone scene (median 0.01-0.35) and old 0.04 flag
    ([0.003, 0.002], True),   # truly blurry throughout
    ([0.0006], True),         # dark/blocked
])
def test_blur_caveat_compares_against_the_sharpest_recent_frame(sharpness, blurry) -> None:
    clock = Clock()
    answer = ask(clock, context_frames(clock, sharpness, issues=["image_blurry"]))
    assert ("The image is a bit blurry." in answer) is blurry
    arabic = ask(clock, context_frames(clock, sharpness, issues=["image_blurry"]), language="ar")
    assert ("الصورة غير واضحة قليلاً." in arabic) is blurry


def test_blur_caveat_without_sharpness_falls_back_to_all_flags() -> None:
    clock = Clock()
    frames = context_frames(clock, [None, None])
    assert not door_view_is_blurry(frames)
    flagged = context_frames(clock, [None], issues=["image_blurry"])
    assert door_view_is_blurry(flagged)
