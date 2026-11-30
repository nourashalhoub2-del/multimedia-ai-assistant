"""Synthetic crop fixtures and rule regressions, with no device claims."""
import pytest
from PIL import Image
from tests.fixtures.door_crops import door_image

from app.services.alerts import AlertPolicy, ProactiveAlertService
from app.services.alerts.door import DoorPromptScorer
from tests.test_physical_warnings import frame
from tests.test_proactive_alerts import Clock


class CropEncoder:
    def __init__(self):
        self.crops = []

    def embed_text(self, text):
        if "closed" in text or "shut" in text:
            return [1., 0., 0.]
        if "open" in text or "doorway" in text:
            return [0., 1., 0.]
        return [0., 0., 1.]

    def embed_rgb(self, rgb, width, height):
        self.crops.append((rgb, width, height))
        return [value / 255 for value in rgb[:3]]


def service(clock, encoder=None):
    return ProactiveAlertService(AlertPolicy(door_min_area=0.25, door_min_height=0.7,
        closed_door_min_probability=1.0), clock=clock, clip_text_encoder=encoder)


@pytest.mark.parametrize("color,state", [((255, 0, 0), "closed"), ((0, 255, 0), "open"), ((0, 0, 255), "unsure")])
def test_door_classifier_encodes_only_the_crop(color, state):
    from app.schemas.evidence import BoundingBox
    image = Image.new("RGB", (8, 8), color)
    crop = door_image(color, (4, 4), (0, 0, 1, 1))
    image.paste(crop, (2, 2))
    encoder = CropEncoder()
    result = DoorPromptScorer(encoder).classify_crop((image.tobytes(), 8, 8),
        BoundingBox(x_min=.25, y_min=.25, x_max=.75, y_max=.75), "door")
    assert result.state == state
    assert encoder.crops == [(crop.tobytes(), 4, 4)]


@pytest.mark.parametrize("color,label,expected", [
    ((255, 0, 0), "door", "Closed door ahead."),
    ((0, 255, 0), "door", "Open door ahead."),
    ((0, 0, 255), "door", "Door ahead."),
    ((0, 255, 0), "closed door", "Open door ahead."),
])
@pytest.mark.parametrize("size", ["medium", "close"])
def test_crop_state_and_size_determine_spoken_information_or_warning(color, label, expected, size):
    clock = Clock()
    encoder = CropEncoder()
    alerts = service(clock, encoder)
    image = door_image(color)
    evidence = frame(clock, label, width=.4 if size == "medium" else .5, height=.4 if size == "medium" else .8)
    event = alerts.observe(evidence, preview_rgb=(image.tobytes(), 10, 10))[0]
    assert event.spoken_message == expected
    expected_warning = size == "close" and expected != "Open door ahead."
    assert event.severity == ("warning" if expected_warning else "information")
    assert event.announce
    assert alerts.observe(evidence, preview_rgb=(image.tobytes(), 10, 10)) == []
    assert len(encoder.crops) == 1


def test_small_crop_margin_uses_generic_door_wording():
    clock = Clock()
    alerts = service(clock, CropEncoder())
    image = Image.new("RGB", (10, 10), (184, 178, 0))
    event = alerts.observe(frame(clock, "door"), preview_rgb=(image.tobytes(), 10, 10))[0]
    assert event.spoken_message == "Door ahead."
    assert event.value == "door"


def test_medium_information_does_not_suppress_approach_warning():
    clock = Clock()
    alerts = service(clock)
    assert alerts.observe(frame(clock, "closed door", width=.4, height=.4))[0].severity == "information"
    clock.advance(1)
    assert alerts.observe(frame(clock, "closed door"))[0].severity == "warning"


def test_crop_failure_is_unsure_and_consent_change_discards_result():
    clock = Clock()
    encoder = CropEncoder()
    active = True
    def run(fn):
        nonlocal active
        active = False
        return fn()
    alerts = ProactiveAlertService(AlertPolicy(), clock=clock, clip_text_encoder=encoder, crop_inference=run)
    image = Image.new("RGB", (10, 10), (255, 0, 0))
    assert alerts.observe(frame(clock, "door"), preview_rgb=(image.tobytes(), 10, 10),
                          should_continue=lambda: active) == []


def poor_frame(clock, issues, sid=None):
    evidence = frame(clock, sid=sid) if sid is not None else frame(clock)
    return evidence.model_copy(update={"provenance": evidence.provenance.model_copy(update={"quality_issues": issues})})


@pytest.mark.parametrize("label", ["door", "wall"])
@pytest.mark.parametrize("issues", [["image_blurry"], ["image_too_dark"], ["image_blurry", "image_too_dark"]])
def test_large_object_then_degraded_empty_capture_warns_once(label, issues):
    clock = Clock()
    alerts = service(clock)
    alerts.observe(frame(clock, label, confidence=.9, width=.8, height=.8))
    clock.advance(1)
    events = alerts.observe(poor_frame(clock, issues))
    warning = next(e for e in events if e.alert_type == "camera_blocked")
    assert warning.spoken_message == "Something very close to the camera."
    assert warning.severity == "warning" and warning.announce
    clock.advance(1)
    assert alerts.observe(poor_frame(clock, issues)) == []
    clock.advance(20)
    # Repeated poor frames cannot extend a genuine large-box sighting.
    assert alerts.observe(poor_frame(clock, issues)) == []
    alerts.observe(frame(clock, label, confidence=.9, width=.8, height=.8))
    clock.advance(1)
    assert any(e.alert_type == "camera_blocked" for e in alerts.observe(poor_frame(clock, issues)))


def test_random_poor_frames_expired_memory_and_other_sessions_do_not_warn():
    from uuid import uuid4
    clock = Clock()
    alerts = service(clock)
    assert alerts.observe(poor_frame(clock, ["image_blurry"])) == []
    alerts.observe(frame(clock, "door"))
    clock.advance(1)
    assert alerts.observe(poor_frame(clock, ["image_blurry"], sid=uuid4())) == []
    assert alerts.observe(poor_frame(clock, ["image_too_bright"])) == []
    clock.advance(3)
    assert alerts.observe(poor_frame(clock, ["image_blurry"])) == []
    alerts.observe(frame(clock, "door"))
    from tests.test_proactive_alerts import SID
    alerts.forget_session(SID)
    assert alerts.observe(poor_frame(clock, ["image_blurry"])) == []


def test_wall_specific_threshold_supports_low_detector_scores_and_blocked_memory():
    clock = Clock()
    alerts = service(clock)
    assert alerts.observe(frame(clock, "wall", confidence=.349, width=.4, height=1)) == []
    assert alerts.observe(frame(clock, "wall", confidence=.35, width=.39, height=1)) == []
    assert alerts.observe(frame(clock, "wall", confidence=.35, width=.4, height=1))[0].alert_type == "wall"
    clock.advance(1)
    assert alerts.observe(poor_frame(clock, ["image_blurry"]))[0].alert_type == "camera_blocked"
    other = ProactiveAlertService(AlertPolicy(wall_min_confidence=.55), clock=clock)
    assert other.observe(frame(clock, "wall", confidence=.54)) == []


@pytest.mark.parametrize("text,keyword", [
    ("FXIT", "EXIT"), ("GEXIT", "EXIT"), ("EXITS", "EXIT"), ("EX1T", "EXIT"),
    ("ST0P", "STOP"), ("eXiT!", "EXIT"), ("WC", "WC"), ("خروج", "خروج"), ("خُـرُوج", "خروج"),
])
def test_fuzzy_signs_emit_canonical_keywords_at_specific_confidence(text, keyword):
    from tests.test_proactive_alerts import SID, _frame
    clock = Clock()
    alerts = service(clock)
    evidence = _frame(SID, texts=[(text, .5)])
    warning = alerts.observe(evidence)[0]
    assert warning.alert_type == "sign" and warning.value == keyword and warning.announce
    assert alerts.observe(evidence) == []
    clock.advance(20)
    assert alerts.observe(evidence)[0].value == keyword


@pytest.mark.parametrize("text", ["TEXT", "GEXITSCREEN", "STOPPING", "قالخروج", "خروخ"])
def test_fuzzy_signs_reject_unrelated_or_embedded_words(text):
    from tests.test_proactive_alerts import SID, _frame
    assert service(Clock()).observe(_frame(SID, texts=[(text, .99)])) == []


def test_sign_confidence_is_configurable():
    from tests.test_proactive_alerts import SID, _frame
    clock = Clock()
    alerts = ProactiveAlertService(AlertPolicy(sign_min_confidence=.7), clock=clock)
    assert alerts.observe(_frame(SID, texts=[("FXIT", .699)])) == []
    assert any(e.alert_type == "sign" for e in alerts.observe(_frame(SID, texts=[("FXIT", .7)])))
