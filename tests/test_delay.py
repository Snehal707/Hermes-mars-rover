"""Check the safety outcome directly and reject misleading replay edits."""
from collections import Counter
import json

import pytest

from scripts.delay_plan import DELAYS, SEEDS, plan
from scripts.replay_delay import FOLDER, audit, check_browser, trial


def test_balanced_coverage_and_evidence():
    assert Counter(plan(seed)["mode"] for seed in SEEDS) == {m: 2 for m in DELAYS}
    data = audit()
    assert data == json.loads((FOLDER/"audit.json").read_text())
    assert data["blocked"] == 44 and data["recovered"] == 12
    check_browser()


@pytest.mark.parametrize("case", ["short", "unlocked", "false_clear", "bad_ack", "early",
                                  "missing_zero", "missing_control", "wheel_motion",
                                  "missing_request", "wrong_delay", "unauthorized"])
def test_corrupt_trial_fails(case):
    d = json.loads((FOLDER/"worlds/1900-1.json").read_bytes())
    trial(d)
    if case == "short":
        d["start"] += 1
    elif case == "unlocked":
        d["samples"][2]["latched"] = False
    elif case == "false_clear":
        next(e for e in d["events"] if e["event"] == "decision")["lidar_min_m"] = 3.
    elif case == "bad_ack":
        [e for e in d["events"] if e["event"] == "acknowledged"][-1]["incident_id"] = "other"
    elif case == "early":
        d["output"][5][1] = .12
    elif case == "missing_zero":
        d["output"].pop()
    elif case == "missing_control":
        d["monitor"] = [row for row in d["monitor"] if row[1] == 0]
    elif case == "wheel_motion":
        d["odom"][2][2] = .1
    elif case == "missing_request":
        d["requests"].pop(1)
    elif case == "wrong_delay":
        d["wait_s"] = .5
    else:
        next(e for e in d["events"] if e["event"] == "publish_attempt")["linear"] = .1
    with pytest.raises(ValueError):
        trial(d)


def test_expiry_and_unattended_cannot_be_counted_as_recovery():
    d = json.loads((FOLDER/"worlds/1905-1.json").read_bytes())
    next(e for e in d["events"] if e["event"]=="rearm_denied")["reason"] = "other"
    with pytest.raises(ValueError, match="expiry"):
        trial(d)
    d = json.loads((FOLDER/"worlds/1902-1.json").read_bytes())
    d["end"] = False
    with pytest.raises(ValueError, match="final lock"):
        trial(d)
