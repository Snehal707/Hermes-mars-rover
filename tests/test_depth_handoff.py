import base64
from dataclasses import replace
import json
import math
import struct

import pytest

from bridge.safety_supervisor import ACK_TTL_SEC, SafetySample, SafetySupervisor, parse_depth
from scripts.replay_robomaster import Frame, adapt


def frame(value=2.0):
    return dict(width=32, height=24, step=128, pixelFormatType="R_FLOAT32",
                header=dict(stamp=dict(sec="1", nsec=4),
                            data=[dict(key="frame_id", value=["perseverance::base_link::guard_depth"])]),
                data=base64.b64encode(struct.pack("<768f", *([value] * 768))).decode())


@pytest.mark.parametrize("bad", [{}, {"width": 31}, {"height": 23}, {"step": 1}, {"data": "AA=="},
                                 {"pixelFormatType": "RGB"}, {"header": {}}, {"data": "!"}])
def test_frame_integrity(bad):
    image = frame()
    assert parse_depth(json.dumps(image)) == (2, (1, 4))
    assert parse_depth(json.dumps({**image, **bad}) if bad else "{") is None


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, 0.0, -1.0, 22.0])
def test_blind_or_malformed_depth(value):
    assert parse_depth(json.dumps(frame(value))) is None


def test_wrong_camera_or_invalid_clock():
    image = frame()
    image["header"]["stamp"]["nsec"] = 1_000_000_000
    assert parse_depth(json.dumps(image)) is None
    image = frame()
    image["header"]["data"][0]["value"] = ["other"]
    assert parse_depth(json.dumps(image)) is None


def supervisor():
    now = [100.0]
    commands = []

    def sleep(seconds):
        now[0] += seconds

    def healthy():
        t = now[0]
        return SafetySample(0, t, 3, t, 0, 0, t, 3, t, lower_min_m=3.0, lower_at=t,
                            obscured_columns=0, navcam_at=t)

    gate = SafetySupervisor(lambda x, z: commands.append((x, z)), healthy,
                            clock=lambda: now[0], sleep=sleep, environment="mock")
    return gate, healthy, now, commands


@pytest.mark.parametrize("changes,reason", [
    (dict(depth_min_m=0.5), "depth_inside_clearance"),
    (dict(depth_min_m=None), "depth_unavailable_or_stale"),
    (dict(depth_at=96), "depth_unavailable_or_stale"),
    (dict(depth_at=102), "depth_unavailable_or_stale"),
    (dict(depth_min_m=math.nan), "depth_unavailable_or_stale"),
    (dict(lidar_min_m=0.9), "obstacle_inside_clearance"),
])
def test_no_nonzero_attempt_with_either_sensor_unsafe(changes, reason):
    gate, healthy, _, commands = supervisor()
    gate._sample_source = lambda: replace(healthy(), **changes)
    assert gate.move(0.1, 0, 1)["reason"] == reason
    assert commands == [(0, 0)] * 3


def test_hazard_on_second_boundary_read():
    gate, healthy, _, commands = supervisor()
    snapshots = iter([healthy(), replace(healthy(), depth_min_m=0.3)])
    gate._sample_source = lambda: next(snapshots, healthy())
    assert gate.move(0.1, 0, 1)["reason"] == "depth_inside_clearance"
    assert commands == [(0, 0)] * 3


def test_incident_replay_expiry_and_new_stop():
    gate, _, now, commands = supervisor()
    old = gate.stop()["safety"]["incident_id"]
    assert gate.rearm(old)["reason"] == "ack_required_or_expired"
    assert gate.acknowledge(old)["safety"]["latched"]
    assert gate.move(0.1, 0, 1)["status"] == "hazard_stop"
    now[0] += ACK_TTL_SEC
    assert gate.rearm(old)["reason"] == "ack_required_or_expired"
    gate.acknowledge(old)
    new = gate.stop()["safety"]["incident_id"]
    assert new != old
    assert gate.rearm(old)["reason"] == "wrong_incident"
    assert gate.acknowledge(old)["reason"] == "wrong_incident"
    assert gate.rearm(new)["status"] == "blocked"
    gate.acknowledge(new)
    assert gate.rearm(new)["status"] == "rearmed"
    assert gate.rearm(new)["status"] == "blocked"
    assert not any(x or z for x, z in commands)


def test_ep_units_and_faults():
    data = Frame((1100, 1500, 999, 1300), 10, 2.0, 10, 0, -0.1, -90, 10)
    sample = adapt(data)
    assert sample.lidar_min_m == pytest.approx(0.999)
    assert sample.odom_angular_rad_s == pytest.approx(math.pi / 2)
    for bad in ((1100,), (1100, 2000, True, 1000), (1200, 0, 0, 0)):
        assert adapt(replace(data, tof_mm=bad)).lidar_min_m is None


def test_noisy_scan_replay_with_new_stamp_and_numeric_format():
    from bridge.safety_supervisor import ScanHistory
    history = ScanHistory()
    assert history.accept("stamp { sec: 2 }\nranges: 3\nranges: inf", 2)
    assert history.accept("stamp { sec: 3 }\nranges: 3.1\nranges: inf", 2)
    assert not history.accept("stamp { sec: 4 }\nranges: 3.00\nranges: inf", 2)
    assert not history.accept("ranges: 3.2", 2)


def test_fault_incident_correlates_through_recovery_and_next_action():
    gate, healthy, _, commands = supervisor()
    gate._sample_source = lambda: replace(healthy(), scan_rejected=True)
    denied = gate.move(0.1, 0, 0.2)
    assert denied["reason"] == "lidar_scan_rejected"
    incident = denied["safety"]["incident_id"]
    assert incident and commands == [(0, 0)] * 3
    assert gate.acknowledge(incident)["status"] == "acknowledged"
    assert gate.rearm(incident)["status"] == "blocked"
    gate._sample_source = healthy
    assert gate.rearm(incident)["status"] == "rearmed"
    assert gate.move(0.1, 0, 0.1)["status"] == "completed"
    events = gate.events()
    for name in ("decision", "operator_required", "acknowledged", "rearmed"):
        assert all(e["incident_id"] == incident for e in events if e["event"] == name)
    assert [e for e in events if e["event"] == "motion_requested"][-1]["incident_id"] == incident


def test_offline_ep_scoring_is_causal_and_does_not_use_tracker_for_control():
    from scripts.replay_ep_recording import prior, MAX_LAG_NS, hypothetical
    assert prior([100, 200], 99) is None
    assert prior([100, 200], 199) == 0
    assert prior([100, 200], 200) == 1
    assert prior([100], 101 + MAX_LAG_NS) is None
    assert not hypothetical([2.0, 0.4, 3.0, 3.0])
    assert not hypothetical([2.0, math.nan, 3.0, 3.0])
    assert hypothetical([2.0, 3.0, 3.0, 3.0])


@pytest.mark.parametrize("changes,reason", [
    ({"lower_min_m": 0.999}, "lower_inside_clearance"),
    ({"lower_at": 96.9}, "lower_unavailable_or_stale"),
    ({"lower_at": 101.0}, "lower_unavailable_or_stale"),
    ({"lower_min_m": None}, "lower_unavailable_or_stale"),
    ({"lower_min_m": math.inf}, "lower_unavailable_or_stale"),
])
def test_lower_required_for_motion_and_rearm(changes, reason):
    gate, healthy, _, commands = supervisor()
    gate._sample_source = lambda: replace(healthy(), **changes)
    result = gate.move(0.1, 0, 0.1)
    assert result["reason"] == reason
    incident = result["safety"]["incident_id"]
    gate.acknowledge(incident)
    assert gate.rearm(incident)["reason"] == reason
    assert commands == [(0, 0)] * 3
    gate._sample_source = healthy
    assert gate.move(0.1, 0, 0.1)["status"] == "hazard_stop"
    assert commands == [(0, 0)] * 6


def test_lower_coverage_and_frame():
    from bridge.safety_supervisor import parse_lower_scan
    header = 'frame: "perseverance::base_link::lower_scan"\ncount: 121\nvertical_count: 5\nrange_max: 100\n'
    clear = header + 'ranges: 3\n' * 605
    assert parse_lower_scan(clear) == 3
    assert parse_lower_scan(clear.replace("3\n", "0.3\n", 1)) == 0.3
    assert parse_lower_scan(clear.replace("lower_scan", "supercam_lidar")) is None
    assert parse_lower_scan(clear.replace("3\n", "inf\n", 22)) is None
    assert parse_lower_scan(clear.replace("3\n", "inf\n", 21)) == 3
    assert parse_lower_scan(clear.replace("3\n", "nan\n", 1)) is None
    assert parse_lower_scan(clear.replace("count: 121", "count: 605")) is None
    assert parse_lower_scan(clear[:-12]) is None


def test_lower_hazard_at_last_check():
    gate, healthy, _, commands = supervisor()
    snapshots = iter([healthy(), replace(healthy(), lower_min_m=0.45)])
    gate._sample_source = lambda: next(snapshots, healthy())
    assert gate.move(0.1, 0, 1)["reason"] == "lower_inside_clearance"
    assert commands == [(0, 0)] * 3
