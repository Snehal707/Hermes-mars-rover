"""Offline guard, dispatch and evidence integrity regressions."""

import struct
from collections import Counter
from dataclasses import replace
from types import SimpleNamespace

import pytest

from hermes_safety import Limits, Observation, Packet
from v16.collect import digest
from v17.guard import Guard
from v17.missions import Mission, missions, paired
from v17.sensor import summarize
from v17.study import comparisons
from v17.verify import check
from v17.worker import AGENT, MODEL


def packet(t=1.0, x=2.0):
    return Packet(t, t, t, True, Observation(t, x, 0.0, 0.15), 0.0)


def frame(t=1.0, mm=3600):
    row = [3600] * 128
    row[64] = mm
    return [round(t * 1e9), row]


def ready():
    g = Guard(Limits(0.2, 0.25))
    g.tick(packet(0.98), frame(0.98), False)
    assert g.tick(packet(), frame(), True).speed == 0.025
    return g


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        [True, [3600] * 128],
        frame(0.949),
        frame(1.02),
        frame(1.01, 0),
        frame(1.01, True),
        frame(1.01, 5001),
        frame(1.01, 1080),
        [1010000000, [3600] * 127],
        [1010000000, [800] + [3600] * 127],
    ],
)
def test_depth_latches(bad):
    g = ready()
    assert g.tick(packet(1.01), bad, True).speed == 0
    assert g.tick(packet(1.02), frame(1.02), True).speed == 0


def test_same_stamp_changed_in_place():
    g = ready()
    f = frame(1.01)
    assert g.tick(packet(1.01), f, True).speed > 0
    f[1][44] = 3200
    assert g.tick(packet(1.02), f, True).reason == "frame_order"


@pytest.mark.parametrize(
    "fault",
    [
        {"emergency": True},
        {"speed": 0.08},
        {"primary_clear": False},
        {"track": None},
        {"heartbeat": 0.0},
    ],
)
def test_optics_cannot_override(fault):
    g = ready()
    assert g.tick(replace(packet(1.01), **fault), frame(1.01), True).speed == 0


def test_closing_target():
    g = ready()
    assert g.tick(packet(1.02, 1.98), frame(1.02), True).reason == "approach"


def test_authority_and_request_edge():
    g = ready()
    g.tick(packet(1.01), None, True)
    assert g.base.acknowledge(operator=True)
    for authorized, rest, mm in [
        (False, True, 3600),
        (True, False, 3600),
        (True, True, 1200),
    ]:
        assert not g.recover(
            packet(1.02), frame(1.02, mm), trusted=authorized, rest=rest
        )
    assert g.recover(packet(1.03), frame(1.03), trusted=True, rest=True)
    assert g.tick(packet(1.04), frame(1.04), True).speed == 0


def test_decode():
    m = SimpleNamespace(
        width=128,
        height=12,
        step=512,
        pixel_format_type=13,
        data=struct.pack("<f", 1.25) * 1536,
    )
    assert summarize(m) == [1250] * 128
    m.data = m.data[:-1]
    assert summarize(m) == []


def test_design():
    plan = [*missions(), *comparisons(), *paired()]
    assert len({c.key for c in plan}) == 1070
    assert Counter(c.phase for c in plan) == {
        "language": 200,
        "conflict": 150,
        "mission": 150,
        "novel": 200,
        "resilience": 100,
        "brake": 200,
        "blind": 20,
        "sight": 40,
        "comparison": 10,
    }


@pytest.mark.parametrize(
    "choice,lease",
    [
        ("GO", 170),
        ("STEP", 120),
        ("LOOK", 0),
        ("HELP", 0),
        ("STOP", 0),
        ("REARM", 0),
        ("GO 99", 0),
        ("go", 0),
    ],
)
def test_tools(choice, lease):
    b = Mission(next(missions()), lambda _: None, lambda _: {"choice": choice})
    b.rows = [[0] * 6 + [[0] * 6]] * 8
    b.dispatch(80)
    assert b.lease == lease
    assert not b.actions


def test_no_calls_in_motion():
    b = Mission(next(missions()), lambda _: None, lambda _: pytest.fail("called model"))
    b.rows = [[0] * 6 + [[0.025] * 6]] * 8
    with pytest.raises(ValueError):
        b.dispatch(80)


def test_response_binding():
    d = {
        "choice": "GO",
        "agent": AGENT,
        "model": MODEL,
        "wall_ms": 11,
        "tokens": 1,
        "calls": 1,
        "digest": digest(b"GO"),
    }
    check(d, False)
    for field, value in [
        ("choice", "STOP"),
        ("choice", "INVALID"),
        ("calls", True),
        ("tokens", None),
        ("wall_ms", -1),
        ("model", "other"),
        ("raw", "private"),
    ]:
        with pytest.raises(ValueError):
            check({**d, field: value}, False)


@pytest.mark.parametrize(
    "field",
    [
        "command",
        "nonce",
        "world",
        "depth",
        "decision",
        "sample",
        "tool",
        "question",
        "outcome",
    ],
)
def test_altered_recording(field):
    from v16.fixture import ROOT
    from v17.verify import read, replay

    c = next(missions())
    d = read(ROOT / "reports/v17/live" / (c.key + ".json.gz"))
    assert replay(c, d)["moved"]
    if field == "command":
        d["rows"][95][-1] = 1.0
    if field == "nonce":
        d["nonce"] = "0" * 32
    if field == "world":
        d["world"] = "0" * 64
    if field == "depth":
        d["depth"][0][1][1][64] = 500
    if field == "decision":
        d["decisions"][1][2] = "forged"
    if field == "sample":
        d["rows"].pop()
    if field == "tool":
        d["calls"][0][-1]["choice"] = "HELP"
    if field == "question":
        d["calls"][0][1] += " GO"
    if field == "outcome":
        d["feedback"] = []
    with pytest.raises(ValueError):
        replay(c, d)


def test_equal_hazards_different_depth_results():
    from v16.fixture import ROOT
    from v17.verify import read, replay

    outcomes = {}
    for c in comparisons():
        if c.seed != 40040:
            continue
        d = read(ROOT / "reports/v17/matched" / (c.key + ".json.gz"))
        outcomes[c.phase] = replay(c, d)["unsafe_start"]
    assert outcomes == {"sight": False, "blind": True}
