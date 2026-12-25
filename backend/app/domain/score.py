"""The 100-point productivity score. Pure functions: no database, no clock.

Five parts, each worth between 0 and 1 for the day:
  task_completion    tasks finished out of those due, planned or finished that day
  time_utilisation   minutes worked out of the daily work goal (capped at 1)
  planned_vs_actual  minutes worked out of minutes planned in the calendar (capped at 1)
  habit_completion   habits done out of habits due
  goal_progress      how close active goals are to the pace they need

A part that does not apply to a day (no tasks, nothing planned, no habits due, no goals)
is left out, and the remaining weights are scaled up to fill the 100 points. So an
empty calendar never drags the score down, and a day with nothing at all has no score.
"""

from typing import Mapping, Sequence

FORMULA_VERSION = 1
COMPONENTS = ("task_completion", "time_utilisation", "planned_vs_actual", "habit_completion", "goal_progress")
DEFAULT_WEIGHTS: dict[str, float] = {
    "task_completion": 30,
    "time_utilisation": 20,
    "planned_vs_actual": 20,
    "habit_completion": 15,
    "goal_progress": 15,
}


def clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def sanitize_weights(raw: object) -> dict[str, float]:
    """Saved weights if they make sense, otherwise the defaults. Unknown keys are dropped."""
    if not isinstance(raw, Mapping):
        return dict(DEFAULT_WEIGHTS)
    out: dict[str, float] = {}
    for name in COMPONENTS:
        v = raw.get(name, DEFAULT_WEIGHTS[name])
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            return dict(DEFAULT_WEIGHTS)
        out[name] = float(v)
    return out if sum(out.values()) > 0 else dict(DEFAULT_WEIGHTS)


def task_completion(total: int, done: int) -> float | None:
    return None if total <= 0 else clamp01(done / total)


def time_utilisation(work_minutes: float, goal_minutes: float) -> float:
    return 0.0 if goal_minutes <= 0 else clamp01(work_minutes / goal_minutes)


def planned_vs_actual(planned_minutes: float, actual_minutes: float) -> float | None:
    """Working more than planned is not punished; working less is."""
    return None if planned_minutes <= 0 else clamp01(min(actual_minutes, planned_minutes) / planned_minutes)


def habit_completion(due: int, done: int) -> float | None:
    return None if due <= 0 else clamp01(done / due)


def goal_progress(pairs: Sequence[tuple[float, float]]) -> float | None:
    """pairs are (achieved so far, expected by now at an even pace), one per active goal."""
    if not pairs:
        return None
    return sum(1.0 if expected <= 0 else clamp01(achieved / expected) for achieved, expected in pairs) / len(pairs)


def compute_score(values: Mapping[str, float | None], weights: Mapping[str, float]) -> tuple[float | None, dict]:
    """Returns (score or None, breakdown). The breakdown shows every part, what it was
    worth after scaling, and the points it earned, so the number can always be explained."""
    live = {k: clamp01(v) for k, v in values.items() if v is not None and weights.get(k, 0) > 0}
    total_weight = sum(weights[k] for k in live)
    breakdown: dict[str, dict] = {}
    score = 0.0
    for name in COMPONENTS:
        raw = values.get(name)
        if name in live and total_weight > 0:
            worth = weights[name] / total_weight * 100
            points = live[name] * worth
            score += points
            breakdown[name] = {"value": round(live[name], 4), "weight": weights.get(name, 0), "worth": round(worth, 2), "points": round(points, 2)}
        else:
            breakdown[name] = {"value": None if raw is None else round(clamp01(raw), 4), "weight": weights.get(name, 0), "worth": 0, "points": None}
    if total_weight <= 0:
        return None, breakdown
    return round(score, 2), breakdown
