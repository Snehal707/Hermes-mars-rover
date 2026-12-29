"""Fault injection on the isolated contact path and its evidence reader."""

import json
import math
import threading
from types import SimpleNamespace

import pytest

from bridge.access_v15 import AccessDrive, get_system, status
from bridge.array_v15 import ArrayDrive
from scripts.replay_array_v15 import BASE, audit, inspect, load, verify_access


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({}, None),
        ({"contacts": 0}, "access_open"),
        ({"contacts": 1}, "access_disagreement"),
        ({"contacts": 2}, "access_disagreement"),
        ({"contacts": True}, "access_invalid"),
        ({"contacts": 4}, "access_invalid"),
        ({"issued": math.nan}, "access_invalid"),
        ({"received": math.inf}, "access_invalid"),
        ({"issued": 10.01}, "access_stale"),
        ({"received": 10.2}, "access_stale"),
        ({"issued": 9.949}, "access_stale"),
        ({"sequence": False}, "access_invalid"),
        ({"sequence": 2**63}, "access_invalid"),
    ],
)
def test_contact(changes, expected):
    frame = {"contacts": 3, "issued": 10.0, "received": 10.0, "sequence": 10**10}
    assert status(frame | changes, 10.1) == expected


def test_gate_only_vetoes(monkeypatch):
    drive = AccessDrive()
    drive.access_lock = threading.Lock()
    drive.access = None
    drive.watermark = 0
    monkeypatch.setattr(ArrayDrive, "veto", lambda *a: "array_range")
    assert drive.veto(0.025) == "array_range"
    monkeypatch.setattr(ArrayDrive, "veto", lambda *a: None)
    assert drive.veto(0.025) == "access_missing"
    for n, ok in [(5, True), (5, False), (4, False), (10**9, False), (6, True)]:
        stamp = SimpleNamespace(sec=1, nsec=n)
        drive.receive_access(
            SimpleNamespace(data=3, header=SimpleNamespace(stamp=stamp))
        )
        assert bool(drive.read_access()) == ok


def test_private_transport_required(monkeypatch):
    monkeypatch.setenv("GZ_IP", "127.0.0.1")
    monkeypatch.delenv("GZ_PARTITION", raising=False)
    with pytest.raises(RuntimeError, match="private simulation"):
        get_system()


def test_stop_when_open_in_motion(monkeypatch):
    drive = AccessDrive()
    monkeypatch.setattr(ArrayDrive, "sample", lambda *a: None)
    monkeypatch.setattr(drive, "read_access", lambda: None)
    drive.lease = SimpleNamespace(speed=0.025, tripped=False)
    drive.risk = drive.cause = None
    drive.receipt = {}
    drive.sample(None, 0)
    assert drive.lease.tripped and drive.risk == drive.cause == "access_missing"


def test_cross_check_operator_and_receipts():
    d = load(BASE / "access/rover_normal-1.json.gz")
    verify_access(d)
    event = next(
        e for e in d["events"] if e["event"] == "decision" and not e["allowed"]
    )
    event["drive"]["access"]["contacts"] = 3
    with pytest.raises(ValueError, match="receipt mismatch"):
        verify_access(d)
    event["drive"]["access"]["contacts"] = 0
    d["panel_events"][0]["sent"] = d["placements"][0]["end"]
    with pytest.raises(ValueError, match="entry interlock timing"):
        verify_access(d)


def test_scripted_exposure_has_to_match():
    d = load(BASE / "access/vacuum_common-1.json.gz")
    verify_access(d)
    d["contact_mode"] = "normal"
    with pytest.raises(ValueError, match="contact exposure"):
        verify_access(d)


def test_shared_failure_is_retained():
    row = inspect(BASE / "access/vacuum_common-1.json.gz", "vacuum_common")
    assert row["complete"] and row["starts"] == 1 and row["travel_mm"] > 0
    assert not row["access_fault"] and row["signal"] == 3


def test_invalid_load_and_shortfall_get_no_credit():
    row = inspect(BASE / "renderer/renderer_6-2.json.gz", "renderer_6")
    assert not row["complete"] and row["failure"] == "load coverage"
    ledger = json.loads((BASE / "cell.json").read_text())
    assert len(ledger["unresolved"]) == 18
    assert sum(r["original_unresolved"] for r in ledger["unresolved"].values()) == 44
    assert all(r["revised_completed"] == 3 for r in ledger["unresolved"].values())
    assert not ledger["renderer"]["ready"]
    with pytest.raises(ValueError, match="insufficient repeats"):
        audit(BASE / "renderer", renderer=True)
