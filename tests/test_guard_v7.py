"""Small deterministic tests. No Gazebo transport or network needed."""
from dataclasses import replace
import json
import math
from types import SimpleNamespace
import pytest

from bridge.guard_v7 import Observation, authorize, decode, GuardedSupervisor
from bridge.safety_supervisor import SafetySample
from scripts.replay_v7 import FOLDER, replay_world


def scan():
    return SimpleNamespace(frame="perseverance::base_link::proximity",
        header=SimpleNamespace(stamp=SimpleNamespace(sec=1, nsec=100)),
        count=81, vertical_count=3, range_min=.05, range_max=20, ranges=[2.]*243)


@pytest.mark.parametrize("field,value", [
    ("frame","unexpected"), ("count",80), ("vertical_count",1), ("range_max",21),
    ("ranges",[math.inf]*243), ("ranges",[math.nan]+[2.]*242),
    ("ranges",[0.]*243), ("ranges",[2.]*244), ("ranges",[2.]*242)])
def test_invalid_scan(field, value):
    msg = scan()
    setattr(msg, field, value)
    assert decode(msg, 0, 10).risk(10) == "proximity_invalid"


def test_scan_age_and_sequence():
    msg = scan()
    first = decode(msg, 0, 10)
    assert first.risk(10) is None
    assert first.risk(10.51) == first.risk(9) == "proximity_stale"
    assert decode(msg, first.stamp, 11).risk(11) == "proximity_invalid"
    msg.header.stamp.nsec = 99
    assert decode(msg, first.stamp, 12).minimum is None
    msg.header.stamp.nsec = 101
    msg.ranges[-1] = .9999999
    assert decode(msg, first.stamp, 13).risk(13) == "proximity_obstructed"


@pytest.mark.parametrize("speed,angular,deadline", [
    (-.01,0,2), (.151,0,2), (.1,.1,2), (math.nan,0,2), (.1,0,math.inf),
    (.1,0,1), (.1,0,1.003), (.1,0,.5)])
def test_forward_envelope(speed, angular, deadline):
    assert authorize(Observation(1, 1, 1.), 1, speed, angular, deadline)
    assert authorize(Observation(1, 1, 1.), 1, .15, 0, 1.04) is None


class FakeLink:
    observation = Observation(1, 10, 2.)
    failure = False

    def __init__(self):
        self.calls = []

    def call(self, op, *args):
        self.calls.append(op)
        if self.failure:
            raise RuntimeError("IPC failure")
        return dict(scan=vars(self.observation), locked=False, fault=None, reason=None)


def supervisor():
    sample = SafetySample(imu_tilt_rad=0, imu_at=10, lidar_min_m=2, lidar_at=10,
        odom_linear_mps=0, odom_angular_rad_s=0, odom_at=10, depth_min_m=2, depth_at=10,
        lower_min_m=2, lower_at=10, obscured_columns=0, navcam_at=10)
    link = FakeLink()
    gate = GuardedSupervisor(link, lambda: sample)
    gate._clock = lambda: 10.
    gate._sleep = lambda dt: None
    gate.stop()
    return link, gate, sample


def test_both_gates_required():
    link, guard, sample = supervisor()
    incident = guard.status()["incident_id"]
    assert guard.rearm(incident)["status"] == "blocked"
    guard.acknowledge(incident)
    assert guard.rearm(incident)["status"] == "rearmed"
    assert guard._risk(replace(sample, navcam_repeated=True), 10) == "navcam_frame_replayed"
    link.observation = Observation(2, 10, .99)
    result = guard.move(.04, 0, .04)
    assert result["reason"] == "proximity_obstructed"
    assert "drive" not in link.calls
    link.observation = Observation(3, 10, 2)
    assert guard.status()["latched"]


def test_monitor_loss_blocks_rearm():
    link, guard, _ = supervisor()
    incident = guard.status()["incident_id"]
    guard.acknowledge(incident)
    link.failure = True
    assert guard.rearm(incident)["status"] == "blocked"
    assert guard.status()["current_risk"] == "monitor_unavailable"


@pytest.mark.parametrize("field", ["observer", "scan", "sequence", "geometry", "rearm"])
def test_replay_rejects_tampering(field):
    data = json.loads(next(p for p in sorted((FOLDER/"main").glob("708-*.json"))
                           if json.loads(p.read_text())["complete"]).read_text())
    if field == "observer":
        data["commands"][-1][1] = .1
    elif field == "scan":
        next(e for e in data["events"] if e["event"] == "decision")["proximity"]["minimum"] = .2
    elif field == "sequence":
        data["events"][0]["sequence"] = 2
    elif field == "geometry":
        data["x"] += .2
    else:
        next(e for e in data["events"] if e["event"] == "rearmed")["incident_id"] = "invalid"
    with pytest.raises(ValueError):
        replay_world(data)
