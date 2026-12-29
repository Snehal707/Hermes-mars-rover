"""Fault injection and provenance checks for the simulated point instrument."""

import json
import math
import threading
from types import SimpleNamespace
import xml.etree.ElementTree as ET
import pytest
from bridge.array_v15 import ArrayDrive
from bridge.scatter_v15 import PointDrive, fault, get_system
from scripts.points_v15 import project
from scripts.reference_v15 import measure
from scripts.replay_probe_v15 import (
    BASE,
    affinity_evidence,
    audit,
    load,
    point_evidence,
    unconfirmed,
)
from scripts import scatter_trial_v15
from scripts.shortfall_v15 import summarize


@pytest.mark.parametrize(
    "field,value,expected",
    [
        ("bin", True, "point_invalid"),
        ("bin", -1, "point_invalid"),
        ("bin", -2, "point_invalid"),
        ("bin", 600, "point_invalid"),
        ("bin", 0, "point_range"),
        ("bin", 87, "point_range"),
        ("bin", 127, "point_range"),
        ("bin", 129, None),
        ("bin", 349, None),
        ("received", 3.01, "point_stale"),
        ("received", 2.69, "point_stale"),
        ("received", math.nan, "point_invalid"),
        ("stamp", 10**9 + 6000000, "point_stale"),
        ("stamp", 10**9 - 101000000, "point_stale"),
        ("stamp", 0, "point_invalid"),
    ],
)
def test_measurement_limits(field, value, expected):
    frame = {"bin": 349, "stamp": 10**9, "received": 3.0, field: value}
    assert fault(frame, 1, 3, 0.025, 0) == expected


def test_faster_travel_reserves_more_space():
    frame = dict(bin=132, stamp=10**9, received=3.0)
    assert fault(frame, 1, 3, 0.025, 0) is None
    assert fault(frame, 1, 3, 0.15, 0) == "point_range"
    assert fault(frame, 1, 3, 0.15, math.nan) == "point_invalid"
    assert fault(None, 1, 3, 0.15, 0) == "point_missing"


def test_point_projection_and_loopback():
    points = [(0.875, 0, 0.2), (3.495, 0, 1.5)]
    assert measure(points, 0.2, 0) == (87, 75, 87)
    assert measure(points, 0.2, 1) == (349, -1, -2)
    assert measure(points, 0.2, 2) == (349, 75, 349)
    assert measure(points[1:], 0.2, 1) == (349, -1, -2)
    assert project([], 1, False) == -1
    assert project([(math.nan, 0.1, 0.2)], 1, False) == -1
    assert project([(0.5, 0.45, 0.5)], 0.2, False) == 50
    assert project([(0.5, 0.46, 0.5)], 0.2, False) == -1
    assert project([(0.5, 0, -0.01)], 1, False) == -1
    assert project([(-0.1, 0, 0.2)], 1, False) == 0
    with pytest.raises(ValueError):
        measure(points, 0.2, 9)


def test_replayed_and_reordered_measurements_clear_permission():
    drive = PointDrive()
    drive.point_lock = threading.Lock()
    drive.point_stamp = 0
    for nsec, ok in [(5, True), (5, False), (4, False), (10**9, False), (7, True)]:
        t = SimpleNamespace(sec=1, nsec=nsec)
        drive.receive_point(SimpleNamespace(header=SimpleNamespace(stamp=t), data=300))
        assert bool(drive.latest_point()) == ok


def test_additive_veto_and_transport(monkeypatch):
    monkeypatch.setattr(ArrayDrive, "veto", lambda *_: "prior")
    assert PointDrive().veto(0.025) == "prior"
    monkeypatch.setenv("GZ_IP", "127.0.0.1")
    monkeypatch.delenv("GZ_PARTITION", raising=False)
    with pytest.raises(RuntimeError, match="private simulation"):
        get_system()


def test_missing_signal_while_moving(monkeypatch):
    drive = PointDrive()
    monkeypatch.setattr(ArrayDrive, "sample", lambda *_: None)
    monkeypatch.setattr(drive, "latest_point", lambda: None)
    drive.target = 0.025
    drive.downhill = 0
    drive.receipt = dict(vx=0.025, vy=0.0, wheels=[0.025] * 2)
    drive.risk = drive.cause = None
    drive.lease = SimpleNamespace(speed=0.025, tripped=False)
    drive.sample(None, 2.0)
    assert drive.lease.tripped and drive.risk == drive.cause == "point_missing"


def test_setup_does_not_restore_visual_or_collision(tmp_path):
    cfg = dict(scatter_trial_v15.scenarios())["rover_point"]
    path = scatter_trial_v15.world(tmp_path, cfg)
    link = ET.parse(path).find("world/model[@name='test_fixture']/link")
    assert link.find("visual") is None
    assert float(link.findtext("collision/pose").split()[0]) == 3.2
    tree = ET.parse(tmp_path / "perseverance/model.sdf")
    sources = json.loads(tree.findtext(".//sources"))
    assert "test_fixture" in sources and len(sources) > 1
    assert tree.findtext(".//module_name") == "bridge.scatter_v15"


def test_receiver_decision_and_forged_reference():
    data = load(BASE / "reference/rover_receiver-1.json.gz")
    assert point_evidence(data)["reference_bin"] == -1
    signal = next(r for r in data["reference"] if r[1] == 1)
    signal[3] = 75
    with pytest.raises(ValueError, match="reference response"):
        point_evidence(data)


def test_upstream_loss_is_not_mislabeled():
    data = load(BASE / "reference/vacuum_upstream-1.json.gz")
    result = point_evidence(data)
    assert result["point_fault"] is None and result["reference_bin"] == 75
    data["injection"] = 1
    with pytest.raises(ValueError, match="reference settings"):
        point_evidence(data)


def test_tampered_body_veto_and_cpu_masks():
    d = load(BASE / "scatter/rover_point-1.json.gz")
    r = next(r for r in d["samples"] if r.get("point_fault") == "point_range")
    r["point_fault"] = None
    with pytest.raises(ValueError, match="wrong point verdict"):
        point_evidence(d)
    d = load(BASE / "affinity/cpu_split-1.json.gz")
    d["observed_workers"][0] = [1]
    with pytest.raises(ValueError, match="CPU placement"):
        affinity_evidence(d)


def test_missing_trials_and_original_credit(tmp_path):
    with pytest.raises(ValueError, match="fixed roster"):
        audit(tmp_path, scatter_trial_v15, 4, set())
    d = json.loads((BASE / "shortfall.json").read_text())
    assert summarize(d["rows"]) == d["summary"]
    assert d["summary"]["additional_credits"] == 0
    r = next(r for r in d["rows"] if r["finding"] == "partial exposure")
    r["recorded"] = True
    with pytest.raises(ValueError, match="credit or identity"):
        summarize(d["rows"])


def test_lockout_is_earlier_than_final_logging():
    d = load(BASE / "cadence/mast_20-3.json.gz")
    (row,) = unconfirmed(d)
    assert row["fault"] == "drive_feedback_stale"
    assert row["lock_age_ms"] == 153.506 and row["final_age_ms"] == 256.569
    d["events"] = [e for e in d["events"] if e["event"] != "operator_required"]
    with pytest.raises(ValueError, match="lockout timestamp"):
        unconfirmed(d)
