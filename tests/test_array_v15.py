"""CPU-only safety checks and adversarial mutations of the private Gazebo record."""

import json
import math
import threading
from types import SimpleNamespace

import pytest

from bridge.array_v15 import BEAMS, ArrayDrive, fault
from bridge.crosscheck_v15 import CrosscheckDrive
from scripts.beam_v15 import scan
from scripts.replay_array_v15 import (
    BASE,
    audit,
    inspect,
    load,
    recovery_check,
    verify_array,
)


def message(stamp, bins):
    return SimpleNamespace(
        header=SimpleNamespace(stamp=SimpleNamespace(sec=1, nsec=stamp)), data=bins
    )


def clear():
    return {"stamp": 10**9, "received": 3.0, "bins": [175] * BEAMS}


@pytest.mark.parametrize(
    "frame,expected",
    [
        (None, "array_missing"),
        ({}, "array_invalid"),
        (dict(clear(), stamp=True), "array_invalid"),
        (dict(clear(), stamp=-1), "array_invalid"),
        (dict(clear(), stamp=949_000_000), "array_stale"),
        (dict(clear(), received=2.6), "array_stale"),
        (dict(clear(), received=3.2), "array_stale"),
        (dict(clear(), stamp=1_056_000_000), "array_stale"),
        (dict(clear(), received=math.inf), "array_invalid"),
        (dict(clear(), bins=[]), "array_invalid"),
        (dict(clear(), bins=[275] * (BEAMS + 1)), "array_invalid"),
        (dict(clear(), bins=[True] * BEAMS), "array_invalid"),
        (dict(clear(), bins=[300] * BEAMS), "array_invalid"),
        (dict(clear(), bins=[-1] * BEAMS), "array_invalid"),
        (dict(clear(), bins=[175] * (BEAMS - 1) + [50]), "array_range"),
        (clear(), None),
    ],
)
def test_frame_rejection(frame, expected):
    assert fault(frame, 1.05, 3.0, 0.025, 0) == expected


def test_speed_reserve_and_boundaries():
    frame = dict(clear(), bins=[55] * BEAMS)
    assert fault(frame, 1, 3, 0.025, 0) is None
    assert fault(frame, 1, 3, 0.15, 0) == "array_range"
    assert fault(frame, 1, 3, math.nan, 0) == "array_invalid"
    assert fault(clear(), 1.10001, 3, 0, 0) == "array_stale"


def test_archive_rejects_repeated_receipt_and_missing_return():
    d = ArrayDrive()
    d.array_lock = threading.Lock()
    d.last_stamp_ns = 0
    for stamp, bins, valid in [
        (1, [170] * BEAMS, True),
        (1, [170] * BEAMS, False),
        (3, [-1] * BEAMS, False),
        (2, [170] * BEAMS, False),
        (4, [171] * BEAMS, True),
        (10**9, [170] * BEAMS, False),
    ]:
        d.receive_array(message(stamp, bins))
        assert bool(d.latest_array()) == valid


def test_array_is_additive(monkeypatch):
    drive = ArrayDrive()
    monkeypatch.setattr(CrosscheckDrive, "veto", lambda *args: "original_veto")
    assert drive.veto(0.025) == "original_veto"


def test_moving_veto_trips_without_erasing_previous_cause(monkeypatch):
    monkeypatch.setattr(CrosscheckDrive, "sample", lambda *args: None)
    d = ArrayDrive()
    d.receipt = dict(vx=0.025, vy=0, wheels=[0.025])
    d.target = 0.025
    d.risk = None
    d.lease = SimpleNamespace(speed=0.025, tripped=False)
    d.downhill = 0
    d.cause = "previous"
    d.latest_array = lambda: None
    d.sample(None, 1.0)
    assert d.risk == "array_missing" and d.lease.tripped and d.cause == "previous"


def test_scan_quantizes_toward_vehicle_and_handles_occlusion():
    wall = (3.50, 0, 0, 0.02, 20)
    front = (0.87, 0, 0, 0.18, 0.45)
    assert scan(1.4, []) == [-1] * BEAMS
    assert scan(1.4, [wall]) == [174] * BEAMS
    bins = scan(1.4, [front, wall])
    assert bins == scan(1.4, [wall, front])
    assert 38 <= min(bins) <= 39 and sum(x < 174 for x in bins) == 5
    assert scan(0.2, [(0.0, 0, 0, 0.1, 0.7)]) == [0] * BEAMS
    assert scan(0.2, [(1, 0, math.pi / 2, 0.3, 0.1), wall])[16] == 47
    assert scan(0.2, [(-1, 0, 0, 0.1, 1), wall]) == [174] * BEAMS


def test_scene_omission_is_a_failure_not_a_protection():
    rows = json.loads((BASE / "array.json").read_text())["attempts"]
    for name in ("rover", "vacuum"):
        for mode, veto, starts in (
            ("displaced", "nearer_geometry", 0),
            ("concealed", "array_range", 0),
            ("omitted", None, 1),
        ):
            group = [
                r for r in rows if r["name"] == name + "_" + mode and r["complete"]
            ]
            assert len(group) == 3
            assert all(r["risk"] == veto and r["starts"] == starts for r in group)
            if starts:
                assert all(r["travel_mm"] > 0 for r in group)
            else:
                assert all(
                    r["travel_mm"] == 0 and r["recovery"] == "completed" for r in group
                )


def test_edited_fault_and_rearm_rejected():
    d = load(BASE / "array/rover_concealed-1.json.gz")
    decision = next(
        e for e in d["events"] if e["event"] == "decision" and not e["allowed"]
    )
    verify_array(d)
    recovery_check(d, decision)
    d["events"] = [e for e in d["events"] if e["event"] != "rearm_denied"]
    with pytest.raises(ValueError, match="incident order"):
        recovery_check(d, decision)
    sample = next(r for r in d["samples"] if r.get("array_fault") == "array_range")
    sample["array_fault"] = None
    with pytest.raises(ValueError, match="wrong array verdict"):
        verify_array(d)


def test_provenance_wrong_key_and_sequence(tmp_path):
    p = BASE / "array/rover_concealed-1.json.gz"
    with pytest.raises(ValueError, match="wrong scenario"):
        inspect(p, "rover_displaced")
    (tmp_path / "rover_concealed-2.json.gz").write_bytes(p.read_bytes())
    with pytest.raises(ValueError, match="unexpected retry"):
        audit(tmp_path, True)
