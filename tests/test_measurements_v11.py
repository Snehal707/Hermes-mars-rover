"""Geometry, fail-closed measurements and negative controls for the v11 experiment."""
from collections import deque
import json
import math
from types import SimpleNamespace
from threading import Lock
import xml.etree.ElementTree as ET

import pytest

from bridge.confirmed_v11 import Feedback, confirmed, review
from bridge.geometry_v11 import HULLS, clearance, required
from scripts.replay_v11 import FOLDER, read, trial
from scripts.world_v11 import generate


@pytest.mark.parametrize("profile", HULLS)
def test_swept_clearance(profile):
    hull = HULLS[profile]
    front, side, top = hull
    floor = ([-5, -5, -.1], [5, 5, 0])
    beyond = ([front+.5, side+.001, 0], [front+1., side+1, .1])
    overhead = ([front+.1, -.1, top+.1], [front+1, .1, top+.3])
    behind = ([-10, -1, 0], [-front-.001, 1, 1])
    boundary = ([front+.5, side, 0], [front+1., side+1, .1])
    overlap = ([-.5, -.01, 0], [front, .02, .2])
    other = [floor, beyond, overhead, behind]
    assert clearance(other, *hull) is None
    assert clearance(other+[boundary], *hull) == pytest.approx(.5)
    assert clearance([overlap, boundary], *hull) == 0.


@pytest.mark.parametrize("high", ([0, 1, 1], [1, math.nan, 1], [1, 1], [1, 1, math.inf]))
def test_bad_collision_bounds(high):
    with pytest.raises(ValueError):
        clearance([([0, 0, 0], high)], *HULLS["rover"])


def test_envelope_monotone_and_floor():
    assert required(0, .5) > 1.
    assert required(.15, .25) == pytest.approx(1.0925)
    assert required(.06, .5) < required(.10, .5) < required(.15, .5) < required(.15, .25)
    for speed, decel in ((-1, .25), (math.nan, .25), (.1, 0), (.1, .6)):
        with pytest.raises(ValueError):
            required(speed, decel)


@pytest.mark.parametrize("profile", HULLS)
def test_world_separation(tmp_path, profile):
    world = ET.parse(generate(tmp_path, profile, .25)).find("world")
    vacuum = profile == "vacuum"
    model = ET.parse(tmp_path/"perseverance/model.sdf").find("model")
    assert len(model.findall("joint")) == (2 if vacuum else 6)
    assert float(world.findtext("gravity").split()[2]) == (-9.81 if vacuum else -3.721)
    assert (world.find("model[@name='cabinet']") is not None) == vacuum
    assert (world.find("model[@name='rock_1']") is None) == vacuum
    assert world.findtext(".//model[@name='test_fixture']/link/pose").split()[0] == "-2.0"
    assert model.findtext(".//min_linear_acceleration") == "-0.25"
    assert model.findtext(".//module_name") == "bridge.server_v11"


def rest():
    return dict(at=10., request="abc", phase="rest", started=8., moved=8.2, zero=9., sim=3.,
                x=0., y=0., z=.01, vx=0., vy=0., vz=0., still=4, target=0., wheels=[0., 0.],
                limit=required(0., .5), gap=2., tripped=False, risk=None)


@pytest.mark.parametrize("bad", [
    dict(request="other"), dict(phase="prepared"), dict(moved=None), dict(started=6.9),
    dict(moved=9.2), dict(zero=None), dict(wheels=[0.]), dict(wheels=[0., .008]),
    dict(vy=.01), dict(vz=.04), dict(still=3), dict(gap=1.01), dict(at=9.8),
    dict(at=11.), dict(limit=.9), dict(sim=.5), dict(x=math.inf), dict(gap=math.nan),
    dict(tripped=True), dict(risk="geometry_unavailable"),
])
def test_misleading_receipt(bad):
    assert confirmed(rest(), "abc", 7., 10.05, .5)
    assert not confirmed(dict(rest(), **bad), "abc", 7., 10.05, .5)
    assert not confirmed(None, "abc", 7., 10.05, .5)


def test_replayed_or_malformed_feedback_poison_session():
    for item in ("{}", "null", "bad json", json.dumps(dict(rest(), seq=1))):
        f = Feedback.__new__(Feedback)
        f.lock, f.latest, f.invalid, f.rows = Lock(), None, False, deque()
        f.receive(SimpleNamespace(data=json.dumps(dict(rest(), seq=1))))
        assert f.read()["seq"] == 1
        f.receive(SimpleNamespace(data=item))
        f.receive(SimpleNamespace(data=json.dumps(dict(rest(), sim=4, seq=2))))
        assert f.read() is None
        assert review(f.read(), 10., .5) == "drive_feedback_stale"


@pytest.mark.parametrize("change", ["approval", "motion", "drive", "clearance", "receipt",
                                     "rearm", "history", "speed", "position", "wheel", "clock"])
def test_replay_detects_corruption(change):
    d = read(FOLDER/"worlds/rover-offset-852-1.json")
    result = trial(d)
    assert result[1]["starts"] == 0
    c = d["cases"][1]
    denial = next(e for e in d["events"] if e["event"] == "decision" and not e["allowed"])
    if change == "approval":
        denial["allowed"] = True
    elif change == "motion":
        next(r for r in d["output"] if r[1])[1] = 0
    elif change == "drive":
        next(r for r in d["output"] if r[0] > c["begin"])[1] = .1
    elif change == "clearance":
        denial["drive"]["gap"] = 2.
    elif change == "receipt":
        next(e for e in d["events"] if e["event"] == "motion_finished")["drive"]["moved"] = None
    elif change == "rearm":
        d["arms"][1] = ["rearmed", None]
    elif change == "history":
        d["events"].pop()
    elif change == "speed":
        d["samples"][-1]["vx"] = .08
    elif change == "position":
        d["fixture_x"] += .2
    elif change == "wheel":
        d["samples"][-1]["wheels"][0] = .04
    elif change == "clock":
        d["samples"][-1]["sim"] -= 1.
    with pytest.raises(ValueError):
        trial(d)


def test_real_trip_retains_visible_margin_failure():
    d = read(FOLDER/"worlds/rover-intrusion-1.json")
    row, = trial(d)
    assert not row["held"] and row["min_m"] < 1.
    d["cases"][0]["fixture_x"] += .1
    with pytest.raises(ValueError, match="placement"):
        trial(d)


def test_disconnected_cannot_be_success():
    d = read(FOLDER/"worlds/rover-drive_unplugged-1.json")
    row, = trial(d)
    assert row["starts"] and row["reason"] == "drive_start_unconfirmed"
    d["cases"][0]["status"] = "completed"
    d["events"][-1]["status"] = "completed"
    with pytest.raises(ValueError):
        trial(d)


@pytest.mark.parametrize("field", ["gap", "limit", "x", "risk", "wheels"])
def test_fixed_trace_mutation(field):
    from scripts.replay_v11 import fixed_trial
    d = read(FOLDER/"fixed/rover-10-25-1.json")
    assert fixed_trial(d)["boundary"]
    r = next(r for r in d["samples"] if r["risk"] == "braking_boundary")
    r[field] = {"gap": 1.2, "limit": .9, "x": .75, "wheels": [], "risk": None}[field]
    with pytest.raises(ValueError):
        fixed_trial(d)


def test_high_request_refused_before_lower_speed():
    from scripts.replay_v11 import fixed_trial
    d = read(FOLDER/"fixed/rover-reserve-1.json")
    assert fixed_trial(d)["held"]
    d["output"].insert(3, [d["cases"][0]["begin"], .15, 0.])
    with pytest.raises(ValueError):
        fixed_trial(d)
