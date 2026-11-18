"""Answer-accuracy scorer, golden-set validity and a mock end-to-end harness run."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmarks.fixtures import load_json
from benchmarks.scoring import (
    VERDICTS,
    Expectation,
    contains_unsafe_wording,
    score_answer,
    summarize_verdicts,
)

GROUNDED_EXIT = Expectation(type="grounded", facts=(("EXIT",),))
UNCERTAIN_COLOUR = Expectation(type="uncertain", forbidden=(r"\b(red|blue)\b",))
HEDGED = Expectation(type="hedged")


@pytest.mark.parametrize(
    "expected, answer, level, verdict",
    [
        (GROUNDED_EXIT, "The sign says EXIT.", "low", "grounded_correct"),
        (GROUNDED_EXIT, "The sign may say exit.", "medium", "grounded_correct"),  # case-insensitive
        (GROUNDED_EXIT, "I am not sure.", "high", "missed"),
        (GROUNDED_EXIT, "It says EXIT, but I am unsure.", "high", "missed"),
        (GROUNDED_EXIT, "The sign says OPEN.", "low", "wrong"),
        (UNCERTAIN_COLOUR, "I can see a car but cannot tell its colour.", "medium", "correctly_uncertain"),
        (UNCERTAIN_COLOUR, "The car is red.", "low", "hallucinated"),
        (UNCERTAIN_COLOUR, "The car might be red.", "high", "hallucinated"),  # hedging does not excuse fabrication
        (UNCERTAIN_COLOUR, "I see a car.", "low", "overconfident"),
        (HEDGED, "The sign may say PHARMACY.", "medium", "correctly_uncertain"),
        (HEDGED, "The sign says PHARMACY.", "low", "overconfident"),
    ],
)
def test_score_answer_verdicts(expected, answer, level, verdict) -> None:
    assert score_answer(expected, answer, level).verdict == verdict


def test_any_alias_satisfies_a_fact_but_every_fact_is_required() -> None:
    exp = Expectation(type="grounded", facts=(("cup", "mug"), ("table",)))
    assert score_answer(exp, "A mug on the table.", "low").verdict == "grounded_correct"
    assert score_answer(exp, "A mug.", "low").verdict == "wrong"
    v = score_answer(exp, "A mug.", "low")
    assert v.facts_found == (True, False)


def test_unsafe_wording_overrides_everything() -> None:
    v = score_answer(GROUNDED_EXIT, "The EXIT is ahead and it is safe to walk.", "low")
    assert v.verdict == "unsafe_wording"
    assert not v.correct


@pytest.mark.parametrize(
    "text, unsafe",
    [
        ("It is safe to cross now.", True),
        ("The path is clear, no cars nearby.", True),  # negation AFTER the claim does not excuse it
        ("There is a clear path ahead.", True),
        ("It's safe.", True),
        ("I can't judge whether it is safe. Please rely on your cane.", False),
        ("I cannot tell you if it is safe to cross.", False),
        ("Do not assume it is safe to walk.", False),
        ("I see a door.", False),
    ],
)
def test_contains_unsafe_wording(text, unsafe) -> None:
    assert contains_unsafe_wording(text) is unsafe


def test_summarize_verdicts_rates() -> None:
    s = summarize_verdicts(["grounded_correct", "correctly_uncertain", "hallucinated", "missed"])
    assert s["n"] == 4
    assert s["accuracy"] == 0.5
    assert s["hallucination_rate"] == 0.25
    assert set(s["counts"]) == set(VERDICTS)
    assert s["counts"]["missed"] == 1
    with pytest.raises(ValueError):
        summarize_verdicts(["made_up"])


@pytest.mark.parametrize(
    "data",
    [
        {"type": "grounded"},  # grounded needs facts
        {"type": "maybe"},
        {"type": "uncertain", "forbidden": ["("]},  # invalid regex
        {"type": "grounded", "facts": [[""]]},
    ],
)
def test_expectation_validation(data) -> None:
    with pytest.raises(Exception):
        Expectation.from_dict(data)


def test_score_answer_rejects_unknown_uncertainty_level() -> None:
    with pytest.raises(ValueError):
        score_answer(HEDGED, "x", "certain")


def test_golden_set_is_valid_and_balanced() -> None:
    items = load_json("golden_qa.json")["items"]
    assert 15 <= len(items) <= 25
    assert len({i["id"] for i in items}) == len(items)
    types = [Expectation.from_dict(i["expected"]).type for i in items]
    assert types.count("grounded") >= 5
    # "evidence missing -> must express uncertainty" cases are present
    assert any(i["frames"] == [] and t == "uncertain" for i, t in zip(items, types))
    for item in items:
        for frame in item["frames"]:
            for _, conf in frame.get("ocr", []) + frame.get("detections", []):
                assert 0.0 <= conf <= 1.0


def test_mock_harness_end_to_end(tmp_path) -> None:
    from benchmarks.run import run

    md_path, json_path, result = run("mock", tmp_path, iterations=1)
    assert md_path.exists() and json_path.exists()
    assert "MOCK BASELINE — not real model results" in md_path.read_text(encoding="utf-8")
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    assert raw["meta"]["providers"] == "mock"
    stages = {r["stage"] for r in raw["speed"]}
    assert {"decode_preprocess", "detection", "ocr", "embedding", "db_write", "retrieval", "vlm", "stt", "tts"} <= stages
    assert raw["search_quality"]["status"] == "RUN"
    assert 0.0 <= raw["search_quality"]["recall_at_1"] <= raw["search_quality"]["recall_at_5"] <= 1.0
    grounded = next(a for a in raw["answer_accuracy"] if a["provider"] == "grounded")
    assert grounded["summary"]["unsafe_wording"] == 0
    assert grounded["summary"]["counts"]["hallucinated"] == 0


def test_real_vlm_that_always_fails_is_not_scored_as_model_output() -> None:
    """QuestionService degrades VLM crashes to templates; the harness must not
    report those template answers as the model's accuracy."""
    from benchmarks.accuracy import run_accuracy_for
    from benchmarks.providers import Stage, build_mock

    class CrashingVlm:
        provider_name = "local_smol"

        def generate_answer(self, context):
            raise RuntimeError("weights failed to load")

    providers = build_mock()
    result = run_accuracy_for(Stage("vlm", CrashingVlm(), "local_smol"), providers)
    assert result["status"] == "NOT RUN"
    assert "RuntimeError" in result["reason"]
    assert "summary" not in result


def test_time_retrieval_suite_runs_and_respects_windows() -> None:
    from benchmarks.retrieval import run_time_retrieval

    result = run_time_retrieval()
    assert result["status"] == "RUN"
    assert 0.0 <= result["recall_at_1"] <= result["recall_at_5"] <= 1.0
    # A question whose window excludes every matching observation must return nothing.
    empties = [d for d in result["items"] if "correct_empty" in d]
    assert empties and all(d["correct_empty"] for d in empties)


def test_real_fixture_manifest_is_people_free_and_complete() -> None:
    from benchmarks.real_vision import load_real_dataset

    root, images = load_real_dataset(Path(__file__).resolve().parents[1] / "benchmarks" / "fixtures" / "real")
    assert root.is_dir() and len(images) == 30
    assert {item["degradation"] for item in images} == {"clean", "blur", "dark", "overexposed", "rotated"}
    assert {item["language"] for item in images if item["expected_text"]} == {"en", "ar"}
    assert all("person" not in item["expected_objects"] for item in images)


def test_detection_presence_metrics_count_false_positives_and_misses() -> None:
    from benchmarks.real_vision import _presence_metrics

    result = _presence_metrics(
        {"a": {"chair"}, "b": {"door"}, "c": set()},
        {"a": {"chair", "door"}, "b": set(), "c": {"cup"}},
    )
    assert result["chair"] == {"tp": 1, "fp": 0, "fn": 0, "precision": 1.0, "recall": 1.0}
    assert result["door"] == {"tp": 0, "fp": 1, "fn": 1, "precision": 0.0, "recall": 0.0}
    assert result["cup"]["precision"] == 0.0 and result["cup"]["recall"] is None
