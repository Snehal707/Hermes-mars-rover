"""Predictive veto, physics profile and independent replay regression checks."""

import math
from xml.etree import ElementTree as ET

import pytest

from bridge.ranging_v13 import echo, forecast, ERROR
from bridge.supervisor_v13 import fan_fault
from scripts.world_v13 import scenarios, world, config
from scripts.replay_v13 import load, trial, source, FOLDER


def scan(x, y, t=1.0):
    return {"returns": {"1": [x, y]}, "sim": t, "lost": False}


@pytest.mark.parametrize("profile,width", [("rover", 1.4), ("vacuum", 0.2)])
def test_approaching_side(profile, width):
    last = scan(1.0, width + 0.5, 0.96)
    current = scan(1.0, width + 0.43)
    assert forecast(profile, current, last, 0.025, 0)["fault"] == "predicted_entry"
    assert not forecast(profile, current, None, 0.025, 0)["fault"]
    assert not forecast(profile, current, scan(1, width + 0.41, 0.96), 0.025, 0)[
        "fault"
    ]
    assert forecast(profile, scan(1, width), None, 0, 0)["fault"] == "fan_range"


def test_motion_in_range_and_downhill():
    current = scan(1.08, 0.5)
    assert (
        forecast("rover", current, scan(1.1, 0.5, 0.96), 0.025, 0)["fault"]
        == "fan_range"
    )
    level = forecast("rover", current, None, 0.025, 0)
    assert not level["fault"]
    hill = forecast("rover", current, None, 0.025, 0.3)
    assert hill["limit"] > level["limit"]
    assert hill["horizon"] > level["horizon"]
    assert forecast("rover", current, None, 0.03, 0.3)["limit"] > hill["limit"]


@pytest.mark.parametrize("jitter", [-ERROR, 0.0, ERROR])
def test_noisy_reading_never_clears_one_metre(jitter):
    result = echo("rover", ([3.4, -0.2, 0.25], [3.58, 0.2, 2.1]), jitter)
    assert forecast("rover", scan(*result), None, 0.0, 0.0)["fault"] == "fan_range"


def test_blind_spots_and_range():
    for box in (
        ([3, 0.0, 0.0], [3.1, 0.1, 0.2]),
        ([3, 6, 0.2], [3.1, 7, 2]),
        ([1, 0, 0], [2, 1, 1]),
        ([9, 0, 0], [10, 1, 1]),
    ):
        assert echo("rover", box, 0) is None


@pytest.mark.parametrize("bad", [math.inf, math.nan, -math.inf])
def test_bad_measurements(bad):
    with pytest.raises(ValueError):
        echo("rover", ([3, 0.0, 0.0], [3.1, 0.1, 1.0]), bad)
    with pytest.raises(ValueError):
        forecast("rover", scan(bad, 1), None, 0.01, 0)
    with pytest.raises(ValueError):
        forecast("rover", scan(1, 1), None, bad, 0)


def test_missing_clock_loss_and_malformed_receipt():
    assert forecast("rover", None, None, 0.02, 0)["fault"] == "fan_missing"
    assert forecast("rover", scan(1, 0), scan(2, 0), 0.02, 0)["fault"] == "fan_clock"
    assert fan_fault({}) and fan_fault(None)
    r = dict(sim=1.02, fan=scan(1.2, 0), forecast={"fault": None})
    assert fan_fault(r) is None
    for t in (1.08, 0.99, math.nan):
        assert fan_fault(dict(r, sim=t)) == "fan_stale"
    assert fan_fault(dict(r, fan=dict(r["fan"], lost=True))) == "fan_missing"
    assert fan_fault(dict(r, forecast=dict(fault="unexpected"))) == "fan_invalid"


@pytest.mark.parametrize(
    "name", ["loss1010", "vacuum02", "dynamic07", "film0", "control01"]
)
def test_world(tmp_path, name):
    d = config(name)
    scene = ET.parse(world(tmp_path, d))
    accel = list(map(float, scene.findtext("world/gravity").split()))
    assert math.hypot(*accel) == pytest.approx(
        9.81 if d["profile"] == "vacuum" else 3.721
    )
    robot = ET.parse(tmp_path / "perseverance/model.sdf")
    assert robot.findtext(".//module_name") == "bridge.server_v13"
    assert (robot.find(".//sensor[@name='external']") is not None) == bool(
        d.get("film")
    )


def test_declared_allocations():
    ids = [name for name, _ in scenarios()]
    assert len(ids) == len(set(ids)) == 222
    assert [
        sum(n.startswith(p) for n in ids)
        for p in ("loss", "dynamic", "control", "vacuum", "fault", "film")
    ] == [100, 50, 30, 30, 6, 6]


def record():
    return next(
        d
        for d in map(load, (FOLDER / "trials").glob("loss1000-*.json.gz"))
        if d["complete"]
    )


@pytest.mark.parametrize(
    "fault",
    [
        "approval",
        "motion",
        "kill",
        "fan",
        "gap",
        "clock",
        "output",
        "sequence",
        "target",
    ],
)
def test_monitor_tampering(fault):
    d = record()
    c = d["cases"][-1]
    r = next(r for r in d["samples"] if r["phase"] == "running")
    if fault == "approval":
        next(e for e in d["events"] if e["event"] == "decision" and e["allowed"])[
            "ticket"
        ] = "unrelated"
    elif fault == "motion":
        r["vx"] += 0.001
    elif fault == "kill":
        c["exitcode"] = 0
    elif fault == "fan":
        r["forecast"]["fault"] = "fan_missing"
    elif fault == "gap":
        r["gap"] = 0.1
    elif fault == "clock":
        r["fan"]["sim"] -= 10
    elif fault == "output":
        d["output"][-1][1] = 0.13
    elif fault == "sequence":
        del d["samples"][50]
    else:
        c["speed"] += 0.001
    with pytest.raises(ValueError):
        trial(d)


def test_source_tampering():
    d = record()
    d["sha256"]["bridge/server_v13.py"] = "0" * 64
    with pytest.raises(ValueError):
        source(d, d["name"])
