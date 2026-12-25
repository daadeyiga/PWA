import pytest

from app.domain.score import (
    COMPONENTS,
    DEFAULT_WEIGHTS,
    compute_score,
    goal_progress,
    habit_completion,
    planned_vs_actual,
    sanitize_weights,
    task_completion,
    time_utilisation,
)


def full(**over):
    base = {k: 1.0 for k in COMPONENTS}
    base.update(over)
    return base


def test_default_weights_add_up_to_100():
    assert sum(DEFAULT_WEIGHTS.values()) == 100


def test_perfect_day_is_100_and_empty_effort_is_0():
    assert compute_score(full(), DEFAULT_WEIGHTS)[0] == 100
    assert compute_score({k: 0.0 for k in COMPONENTS}, DEFAULT_WEIGHTS)[0] == 0


def test_weighted_mix():
    values = full(task_completion=0.5, time_utilisation=0.0)  # loses 15 and 20 points
    assert compute_score(values, DEFAULT_WEIGHTS)[0] == 65


def test_parts_that_do_not_apply_are_left_out_and_the_rest_fill_100():
    # only tasks (30) and time (20) apply: 50 points of weight scaled to 100
    values = {"task_completion": 1.0, "time_utilisation": 0.5, "planned_vs_actual": None, "habit_completion": None, "goal_progress": None}
    score, b = compute_score(values, DEFAULT_WEIGHTS)
    assert score == 80  # (30 + 10) / 50
    assert b["task_completion"]["worth"] == 60 and b["time_utilisation"]["worth"] == 40
    assert b["habit_completion"]["points"] is None and b["habit_completion"]["worth"] == 0
    assert round(sum(x["points"] for x in b.values() if x["points"] is not None), 2) == score


def test_nothing_applicable_means_no_score():
    assert compute_score({k: None for k in COMPONENTS}, DEFAULT_WEIGHTS)[0] is None


def test_zero_weight_parts_are_ignored():
    weights = {**DEFAULT_WEIGHTS, "task_completion": 0}
    score, b = compute_score(full(task_completion=0.0), weights)
    assert score == 100 and b["task_completion"]["points"] is None


def test_values_outside_0_to_1_are_clamped():
    assert compute_score(full(task_completion=3.0), DEFAULT_WEIGHTS)[0] == 100
    assert compute_score({"task_completion": -1.0}, DEFAULT_WEIGHTS)[0] == 0


def test_components():
    assert task_completion(0, 0) is None and task_completion(4, 3) == 0.75
    assert task_completion(2, 5) == 1.0  # more done than due is still just full marks
    assert time_utilisation(180, 360) == 0.5 and time_utilisation(500, 360) == 1.0 and time_utilisation(10, 0) == 0.0
    assert planned_vs_actual(0, 120) is None
    assert planned_vs_actual(120, 60) == 0.5 and planned_vs_actual(120, 300) == 1.0
    assert habit_completion(0, 0) is None and habit_completion(4, 3) == 0.75


def test_goal_progress():
    assert goal_progress([]) is None
    assert goal_progress([(5, 10)]) == 0.5
    assert goal_progress([(5, 10), (10, 10)]) == 0.75
    assert goal_progress([(20, 10)]) == 1.0
    assert goal_progress([(0, 0)]) == 1.0  # nothing was expected yet


def test_sanitize_weights():
    assert sanitize_weights(None) == DEFAULT_WEIGHTS
    assert sanitize_weights("x") == DEFAULT_WEIGHTS
    assert sanitize_weights({"task_completion": -5}) == DEFAULT_WEIGHTS
    assert sanitize_weights({"task_completion": "a"}) == DEFAULT_WEIGHTS
    assert sanitize_weights({k: 0 for k in COMPONENTS}) == DEFAULT_WEIGHTS
    custom = sanitize_weights({"task_completion": 50, "extra": 9})
    assert custom["task_completion"] == 50 and "extra" not in custom and custom["habit_completion"] == 15
    assert sanitize_weights({"task_completion": True}) == DEFAULT_WEIGHTS


@pytest.mark.parametrize("v", [0.0, 0.33, 0.9])
def test_points_never_exceed_worth(v):
    _, b = compute_score(full(task_completion=v), DEFAULT_WEIGHTS)
    for x in b.values():
        assert x["points"] is None or x["points"] <= x["worth"] + 1e-9
