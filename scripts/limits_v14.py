"""Post-run analysis. No actuator output. All distances are metres."""

import math

from bridge.geometry_v11 import FLOOR


def reserve(speed, brake, reaction=0.0, allowance=0.0):
    """Maximum travel under constant delay speed then constant deceleration."""
    if (
        any(
            type(v) not in (int, float) or not math.isfinite(v) or v < 0
            for v in (speed, brake, reaction, allowance)
        )
        or brake == 0
    ):
        raise ValueError("invalid braking assumption")
    return allowance + speed * reaction + speed**2 / (2 * brake)


def classify(first, minimum, speed, brake, rested):
    """Describe feasibility *from observed entry* for a fixed forward face."""
    if (
        not all(math.isfinite(v) for v in (first, minimum))
        or not 0 <= minimum <= first
        or type(rested) is not bool
    ):
        raise ValueError("invalid observation")
    travel = reserve(speed, brake)
    if first < FLOOR:
        return "inside_at_rest" if rested else "inside_at_entry"
    if minimum < FLOOR:
        return "lost_after_entry"
    if first - FLOOR < travel:
        return "held_below_model"
    return "held"


def intrusion(d, item):
    first = next(r for r in d["samples"] if r["sim"] == item["entry_sim"])
    pre = next(r for r in d["samples"] if r["seq"] == d["cases"][0]["pre"])
    rested = item["confirmed_rest_at_entry"]
    speed = max(0.0, first["vx"])
    decel = d["brake"]
    g = item["first_m"]
    # Counterfactual holding the recorded fixture trajectory fixed. Re-running
    # the controller would change the relative placement in these worlds.
    frozen = g + first["x"] - pre["x"]
    if not math.isclose(g, first["gap"], abs_tol=1e-9):
        raise ValueError("entry mismatch")
    return {
        "first_m": g,
        "min_m": item["gap_m"],
        "entry_mps": speed,
        "state": classify(g, item["gap_m"], speed, decel, rested),
        "rest_before_ms": item["before_entry_ms"],
        "post_entry_mm": item["closure_mm"],
        "ideal_headroom_mm": round(1000 * (g - FLOOR - reserve(speed, decel)), 5),
        "policy_headroom_mm": round(
            1000 * (g - FLOOR - reserve(speed, decel, 0.25, 0.01)), 5
        ),
        "frozen_trigger_gap_m": round(frozen, 7),
    }


def bench_result(d, result):
    if result["boundary"]:
        rows = [
            r
            for r in d["samples"]
            if r.get("phase") == "running"
            and r.get("tripped")
            and r.get("risk") == "braking_boundary"
        ]
        veto = rows[0]
        speed = max(0.0, veto["vx"])
        ideal = reserve(speed, d["brake"])
        result.update(
            veto_speed=speed,
            ideal_mm=round(1000 * ideal, 4),
            model_error_mm=round(result["from_veto_mm"] - 1000 * ideal, 4),
            reserved_mm=round(1000 * reserve(speed, d["brake"], 0.25, 0.01), 4),
        )
    return result
