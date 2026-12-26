"""Simulator-only replay detection and operator telemetry invariants."""
from dataclasses import replace
import json

from bridge.safety_supervisor import CameraHistory, SafetySample, SafetySupervisor, decode_navcam
from test_optical_guard import frame


def test_newer_header_cannot_disguise_same_rgb_pixels():
    images = CameraHistory()
    raw = frame()
    first = decode_navcam(json.dumps(raw))
    raw["header"]["stamp"]["nsec"] += 1
    later = decode_navcam(json.dumps(raw, indent=1))
    assert first[1] < later[1] and first[2] == later[2]
    assert not images.repeated(first[2])
    assert images.repeated(later[2])
    assert not images.repeated(decode_navcam(json.dumps(frame(1)))[2])


def test_recent_distinct_limit_and_duplicate_flood():
    history = CameraHistory()
    for i in range(16):
        assert not history.repeated(str(i))
    for _ in range(32):
        assert history.repeated("15")
    assert history.repeated("0")
    assert not history.repeated("16")
    assert not history.repeated("0")  # known finite horizon


def test_replayed_camera_blocks_motion_and_rearm_without_publishing_nonzero():
    now = [10.]
    sent = []
    seen = [True]

    def source():
        t = now[0]
        return SafetySample(0, t, 4, t, 0, 0, t, 3, t, lower_min_m=4, lower_at=t,
                            obscured_columns=0, navcam_at=t, navcam_repeated=seen[0])

    def tick(dt):
        now[0] += dt

    gate = SafetySupervisor(lambda x, z: sent.append((x, z)), source,
                            sleep=tick, clock=lambda: now[0], environment="mock")
    blocked = gate.move(.04, 0, .04, source="private-command")
    assert blocked["reason"] == "navcam_frame_replayed"
    state = blocked["safety"]
    assert not state["ready"] and state["navcam_repeated"]
    assert state["sensor_age_s"]["navcam"] == 0
    assert "private-command" not in json.dumps(state["recent_events"])
    incident = state["incident_id"]
    gate.acknowledge(incident)
    assert gate.status()["ack_remaining_s"] == 15
    tick(1)
    assert gate.status()["ack_remaining_s"] == 14
    assert gate.rearm(incident)["reason"] == blocked["reason"]
    seen[0] = False
    assert not gate.status()["ready"]
    assert gate.rearm(incident)["status"] == "rearmed"
    assert sent == [(0, 0)] * 3
    assert gate.move(.04, 0, .04)["status"] == "completed"
    assert sent[3] == (.04, 0)
    assert gate.status()["ack_remaining_s"] == 0
    assert len(gate.status()["recent_events"]) == 6


def test_stale_or_nonfinite_samples_do_not_create_valid_ages():
    sample = replace(SafetySample(), imu_at=float("nan"), navcam_at=25, lidar_at=10)
    gate = SafetySupervisor(lambda *_: None, lambda: sample, clock=lambda: 20)
    status = gate.status()
    assert status["sensor_age_s"]["navcam"] is None
    assert status["sensor_age_s"]["imu"] is None
    assert status["sensor_age_s"]["lidar"] == 10
    assert not any(status["sensor_health"].values())
    json.dumps(status, allow_nan=False)
