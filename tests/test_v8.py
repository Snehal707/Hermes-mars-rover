import json
from types import SimpleNamespace

import pytest

from bridge.witness_v8 import Receipt, assess, validate
from scripts.replay_v8 import FOLDER, crash, perception
from scripts.world_v8 import plan


def test_witness_requires_an_exact_source_match_and_current_clear_scan():
    sample = SimpleNamespace(lidar_stamp=(2, 1), lidar_min_m=3.2)
    row = Receipt((2, 1), 3.2, 1.)
    assert assess(sample, row, row, 1.5) is None
    assert assess(sample, None, row, 1.) == "witness_missing"
    assert assess(sample, row, row, 1.501) == "witness_stale"
    assert assess(sample, row, row, .9) == "witness_stale"
    assert assess(sample, row, Receipt((2, 2), .8, 1.1), 1.2) == "witness_obstructed"
    sample.lidar_min_m = 3.3
    assert assess(sample, row, row, 1.2) == "witness_disagreement"


@pytest.mark.parametrize("fault", ["frame", "nan", "missing", "blind", "clock"])
def test_witness_rejects_malformed_scans(fault):
    stamp = SimpleNamespace(sec=1, nsec=0)
    msg = SimpleNamespace(header=SimpleNamespace(stamp=stamp), frame="perseverance::base_link::supercam_lidar",
                          count=360, vertical_count=16, range_min=.1, range_max=100, ranges=[2.] * 5760)
    assert validate(msg, 1.).minimum == 2
    if fault == "nan":
        msg.ranges[-1] = float("nan")
    elif fault == "missing":
        msg.ranges.pop()
    elif fault == "blind":
        msg.ranges = [float("inf")] * 5760
    elif fault == "frame":
        msg.frame = "other"
    else:
        stamp.nsec = 10**9
    assert validate(msg, 1.).minimum is None


@pytest.mark.parametrize("fault", ["control", "timing", "resume", "exit", "speed", "friction", "odom"])
def test_monitor_loss_audit_detects_tampering(fault):
    d = json.loads((FOLDER/"worlds/1000-1.json").read_text())
    assert crash(d)["rest_ms"] > 0
    if fault == "control":
        d["control"] = "blocked"
    elif fault == "timing":
        d["kill"] = d["start"]
    elif fault == "resume":
        d["output"][-1][1] = .08
    elif fault == "exit":
        d["exitcode"] = 0
    elif fault == "odom":
        d["odom"][-1][2] = .08
    else:
        d[fault] = plan(1000)[fault] + .01
    with pytest.raises(ValueError):
        crash(d)


@pytest.mark.parametrize("mode", ["hidden", "substitute", "raised", "original", "level"])
def test_perception_keeps_failures_and_checks_source(mode):
    d = json.loads((FOLDER/f"perception/{mode}-1.json").read_text())
    rows = perception(d)
    if mode == "hidden":
        assert all(r["allowed"] for r in rows)
    if mode == "substitute":
        assert all(r["reason"] == "witness_disagreement" for r in rows[1:])
    d["cases"][1]["mast"] += 1
    with pytest.raises(ValueError):
        perception(d)
