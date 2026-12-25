"""Optical interlock and joint scan replay tests. No Gazebo required."""
import base64
from dataclasses import replace
import json

import pytest
from bridge.safety_supervisor import (
    MAX_FLAT_RUN, SafetySample, SafetySupervisor, ScanHistory, parse_navcam,
)


def frame(blocked_pixels=0):
    def row(level):
        return b"\x73" * (3 * blocked_pixels) + bytes([level]) * (3 * (1280 - blocked_pixels))
    data = row(190) * 320 + row(90) * 640
    return dict(header=dict(stamp=dict(sec="5", nsec=3),
                            data=[dict(key="frame_id", value=["perseverance::base_link::navcam_left"])]),
                width=1280, height=960, step=3840, pixelFormatType="RGB_INT8",
                data=base64.b64encode(data).decode())


def test_sky_ground_transition_and_full_height_obstruction():
    assert parse_navcam(json.dumps(frame())) == (0, (5, 3))
    assert parse_navcam(json.dumps(frame(160))) == (MAX_FLAT_RUN, (5, 3))
    assert parse_navcam(json.dumps(frame(1280))) == (96, (5, 3))


@pytest.mark.parametrize("change", [{"width": 1279}, {"step": 3810}, {"header": {}},
                                     {"data": "AAAA"}, {"pixelFormatType": "BGR_INT8"}])
def test_navcam_bad_frame(change):
    assert parse_navcam(json.dumps({**frame(), **change})) is None


@pytest.mark.parametrize("fault,reason", [
    (dict(obscured_columns=12), "navcam_view_obscured"),
    (dict(obscured_columns=96), "navcam_view_obscured"),
    (dict(obscured_columns=None), "navcam_unavailable_or_stale"),
    (dict(navcam_at=90), "navcam_unavailable_or_stale"),
    (dict(low_scan_innovation=True), "scans_nearly_repeated"),
])
def test_clear_ranges_cannot_override_veto(fault, reason):
    now = [100.]
    commands = []

    def read():
        t = now[0]
        sample = SafetySample(0, t, 4, t, 0, 0, t, 4, t, lower_min_m=4, lower_at=t,
                              obscured_columns=0, navcam_at=t)
        return replace(sample, **fault)

    def sleep(delta):
        now[0] += delta

    gate = SafetySupervisor(lambda x, z: commands.append((x, z)), read,
                            clock=lambda: now[0], sleep=sleep, environment="mock")
    response = gate.move(0.1, 0, 0.1)
    assert response["reason"] == reason
    incident = response["safety"]["incident_id"]
    gate.acknowledge(incident)
    assert gate.rearm(incident)["reason"] == reason
    assert commands == [(0, 0)] * 3


def test_small_changes_and_infinite_rays():
    history = ScanHistory()

    def scan(v):
        return ("ranges: inf\n" * 300) + (f"ranges: {v}\n" * 150)

    assert history.accept(scan(3.0), 450) and not history.low_innovation
    assert history.accept(scan(3.002), 450) and history.low_innovation
    assert history.accept(scan(3.04), 450) and not history.low_innovation
    assert not history.accept(scan(3.0), 450)
