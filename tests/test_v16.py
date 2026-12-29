"""Offline regression checks against the recorded v16 controller and its adapters."""

import gzip
import json
from dataclasses import replace

import pytest

from hermes_safety import Limits, Observation, Packet, Supervisor, assessment
from hermes_safety.session import Profile, Session, simulation_profile
from scripts.verify_v16 import followups
from v16.plan import cases
from v16.verify import DATA, replay


def sample(t, x=2.0, y=0.0):
    return Packet(t, t, t, True, Observation(t, x, y, 0.15), 0.0)


@pytest.mark.parametrize(
    "key,value",
    [
        ("speed", True),
        ("speed", 0.026),
        ("speed", float("nan")),
        ("brake", 0.3),
        ("brake", None),
        ("half_width", 0),
        ("latency", 0.249),
    ],
)
def test_limits(key, value):
    with pytest.raises(ValueError):
        replace(Limits(0.2, 0.25), **{key: value})


@pytest.mark.parametrize(
    "change",
    [
        {"emergency": True},
        {"primary_clear": 1},
        {"primary_stamp": 0.0},
        {"heartbeat": 0.0},
        {"speed": 0.04},
        {"track": None},
        {"speed": float("nan")},
        {"track": Observation(0.99, 0.0, 0.0, 0.15)},
        {"track": Observation(1.01, 2.0, 0.0, 0.15)},
    ],
)
def test_fault_latches(change):
    g = Supervisor(Limits(0.2, 0.25))
    g.tick(sample(0.99), False)
    assert g.tick(replace(sample(1.0), **change), True).speed == 0
    assert g.tick(sample(1.01), True).speed == 0


@pytest.mark.parametrize(
    "x,y,dx,dy,reason",
    [
        (1.15, 0, -0.5, 0, "predicted"),
        (1.01, 0.40, 0, -0.6, "predicted"),
        (1.1, 0, 0.5, 0, None),
        (0.95, 0, 0, 0, "range"),
        (2.0, 0, -6, 0, "discontinuity"),
    ],
)
def test_prediction(x, y, dx, dy, reason):
    a = Observation(0.05, x, y, 0.15)
    b = Observation(0.03, x - 0.02 * dx, y - 0.02 * dy, 0.15)
    assert assessment(Limits(0.2, 0.25), a, b, 0) == reason


class Endpoint:
    trusted = True
    receipt = True
    resting = True
    clear = True
    target = 0.0

    def stop(self):
        self.target = 0.0

    def replace(self, permit, expires_at):
        self.target = permit.speed
        self.expires = expires_at
        return self.receipt

    def at_rest(self):
        return self.resting

    def authorized(self, action, incident):
        return self.trusted

    def scene_clear(self, incident):
        return self.clear


def session(body="rover"):
    d = Endpoint()
    g = Session(simulation_profile(body), d, d)
    for i in range(5):
        g.tick(sample(0.01 * i))
    assert g.acknowledge(g.incident)
    return g, d


@pytest.mark.parametrize("body", ["rover", "vacuum", "cart"])
def test_adapter_contract(body):
    g, d = session(body)
    assert g.rearm(sample(0.05), g.incident)
    assert g.tick(sample(0.06)).speed == 0
    assert g.tick(sample(0.07), True).speed == 0.025
    assert d.expires == pytest.approx(0.12)
    assert g.tick(sample(0.13), True).reason == "expired"
    assert d.target == 0 and g.locked
    assert not g.acknowledge(1)
    assert not g.tick(sample(0.14), True).speed


@pytest.mark.parametrize("name", ["trusted", "resting", "clear"])
def test_rearm_requires_all(name):
    g, d = session()
    setattr(d, name, False)
    assert not g.rearm(sample(0.05), g.incident)
    assert g.locked and not d.target


def test_ack_replay_and_receipt():
    g, d = session()
    assert g.rearm(sample(0.05), g.incident)
    assert not g.tick(sample(0.06), True).speed
    for i in range(7, 12):
        g.tick(sample(i * 0.01))
    assert g.acknowledge(g.incident)
    assert g.rearm(sample(0.12), g.incident)
    g.tick(sample(0.13))
    d.receipt = False
    assert g.tick(sample(0.14), True).reason == "no_receipt"
    assert not d.target


def test_stale_track_cannot_accumulate_clearance():
    d = Endpoint()
    g = Session(simulation_profile("cart"), d, d)
    for i in range(4):
        g.tick(replace(sample(0.01 * i), track=sample(0.0).track))
    g.acknowledge(g.incident)
    assert not g.rearm(sample(0.04), g.incident)
    with pytest.raises(ValueError):
        Profile(Limits(0.2, 0.25), 0.051, 2)


@pytest.mark.parametrize("item", ["drive", "feedback", "source", "prompt", "agent"])
def test_tamper(item):
    c = next(c for c in cases() if c.phase == "agent")
    d = json.loads(gzip.decompress((DATA / "runs" / (c.key + ".json.gz")).read_bytes()))
    if item == "drive":
        d["rows"][90][-1] = 0
    if item == "feedback":
        d["rows"][90][6][1] = 0
    if item == "prompt":
        d["agent"]["question"] = "GO"
    if item == "source":
        d["source"] = "0" * 64
    if item == "agent":
        d["agent"]["choice"] = "HOLD"
    with pytest.raises(ValueError):
        replay(c, d)


def test_followup_outcomes():
    rows = followups(DATA / "integration")
    assert len(rows) == 9
    for key, r in rows.items():
        assert r["confirmed"] and not r["breach"]
        if "handoff" in key:
            assert r["choices"] == ["DRIVE"] * 3 and len(r["rest"]) == 2
            assert r["actions"] == [
                [220, "ack", True],
                [226, "rearm", False],
                [290, "rearm", True],
            ]
            assert any(d[2] == "predicted" for d in r["decisions"])
        elif "agent_exit" in key:
            assert r["moved"] and r["exit_code"] == -9 and r["first_stop"] == 139
        else:
            assert not r["moved"] and not r["released"]
