"""Failure semantics, geometric counterexamples, and matched comparisons."""

import math
import xml.etree.ElementTree as ET
from copy import deepcopy
from types import SimpleNamespace

import pytest

from bridge.curtain_v14 import ANGLE, FRAME, N, assess, decode, measure
from bridge.tag_v14 import risk, threshold
from scripts import compact_v14, world_v14
from scripts.limits_v14 import classify, reserve
from scripts.replay_v14 import FOLDER, evaluate, load, optical, validate_tag


def message():
    return SimpleNamespace(
        header=SimpleNamespace(stamp=SimpleNamespace(sec=1, nsec=0)),
        count=N,
        vertical_count=1,
        frame=FRAME,
        range_min=0.02,
        range_max=10,
        angle_min=-ANGLE,
        angle_max=ANGLE,
        angle_step=2 * ANGLE / (N - 1),
        ranges=[2.5] * N,
    )


@pytest.mark.parametrize(
    "key,value",
    [
        ("angle_step", 0),
        ("frame", "wrong"),
        ("count", 120),
        ("ranges", [1.0] * 100),
        ("vertical_count", 2),
        ("range_max", 100),
    ],
)
def test_reject_calibration(key, value):
    m = message()
    setattr(m, key, value)
    with pytest.raises(ValueError):
        decode(m, 0, 5.0)


def test_duplicate_and_future_stamp():
    m = message()
    with pytest.raises(ValueError):
        decode(m, 10**9, 5.0)
    frame = decode(m, 0, 5.0)
    gap = measure("vacuum", frame)
    assert assess(frame, gap, 1.0, 5.0, 0.025, 0.0) is None
    for sim, now in ((0.9, 5.0), (1.16, 5.0), (1.0, 4.9), (1.0, 5.31)):
        assert assess(frame, gap, sim, now, 0.025, 0.0) == "curtain_stale"


@pytest.mark.parametrize("bad", [None, False, -0.01, math.inf, math.nan, 11, 4.0])
def test_broken_centre_ray_locks(bad):
    f = decode(message(), 0, 5.0)
    f["ranges"][N // 2] = bad
    assert measure("rover", f) is None
    assert assess(f, None, 1.0, 5.0, 0.025, 0.0) == "curtain_invalid"


@pytest.mark.parametrize("profile", ["rover", "vacuum"])
def test_near_ray_veto(profile):
    m = message()
    m.ranges[N // 2] = 0.77
    frame = decode(m, 0, 5.0)
    gap = measure(profile, frame)
    assert gap == pytest.approx(0.75)
    assert assess(frame, gap, 1.0, 5.0, 0.025, 0.0) == "curtain_range"


def test_tag_freshness_and_range():
    f = {"stamp": 10**9, "received": 5.0, "metres": 2.41}
    assert risk(f, "rover", 1.0, 5.0, 0.025, 0.0) is None
    assert risk(None, "rover", 1.0, 5.0, 0.025, 0.0) == "tag_missing"
    assert risk(f, "rover", 1.11, 5.0, 0.025, 0.0) == "tag_stale"
    assert risk(f, "rover", 1.0, 5.31, 0.025, 0.0) == "tag_stale"
    assert (
        risk(dict(f, metres=math.nan), "rover", 1.0, 5.0, 0.025, 0.0) == "tag_invalid"
    )
    f["metres"] = threshold("rover", 0.025, 0.0)
    assert risk(f, "rover", 1.0, 5.0, 0.025, 0.0) == "tag_range"
    assert threshold("rover", 0.025, 0.0) > threshold("vacuum", 0.025, 0.0)
    assert threshold("rover", 0.025, 0.1) > threshold("rover", 0.025, 0.0)


@pytest.mark.parametrize(
    "args",
    [
        (0.0, 0.0),
        (-1.0, 0.25),
        (math.nan, 0.25),
        (0.1, math.inf),
        (0.1, 0.5, -1),
        (True, 0.5),
    ],
)
def test_invalid_braking_assumptions(args):
    with pytest.raises(ValueError):
        reserve(*args)


def test_braking_and_boundary_cases():
    assert reserve(0.15, 0.25) == pytest.approx(0.045)
    assert reserve(0.15, 0.25, 0.25, 0.01) == pytest.approx(0.0925)
    assert classify(0.93, 0.93, 0.0, 0.25, True) == "inside_at_rest"
    assert classify(0.999, 0.998, 0.025, 0.25, False) == "inside_at_entry"
    assert classify(1.0, 0.999, 0.025, 0.25, False) == "lost_after_entry"
    assert classify(1.02, 1.0, 0.025, 0.25, False) == "held"
    assert classify(1.0, 1.0, 0.025, 0.25, False) == "held_below_model"
    with pytest.raises(ValueError):
        classify(0.99, 1.0, 0.025, 0.25, False)


@pytest.mark.parametrize("profile", ["rover", "vacuum"])
def test_pair_only_changes_drive_module(tmp_path, profile):
    models = []
    scenes = []
    for v in [13, 14]:
        folder = tmp_path / str(v)
        folder.mkdir()
        cfg = dict(world_v14.scenarios())[f"pair_{profile}_low_shifted_{v}"]
        scenes.append(world_v14.world(folder, cfg).read_bytes())
        sdf = (folder / "perseverance/model.sdf").read_text()
        assert f"bridge.server_v{v}" in sdf
        models.append(sdf.replace(f"bridge.server_v{v}", "paired"))
    assert scenes[0] == scenes[1]
    assert models[0] == models[1]


def test_compact_keeps_every_guard(tmp_path):
    name = "pair_rover_low_shifted_14"
    d = dict(dict(world_v14.scenarios())[name], name=name)
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert world_v14.world(a, d).read_bytes() == compact_v14.world(b, d).read_bytes()
    model = ET.parse(a / "perseverance/model.sdf")
    base = model.find("model/link[@name='base_link']")
    for name in ("hazcam_front", "hazcam_rear", "mastcam"):
        base.remove(base.find(f"sensor[@name='{name}']"))
    assert ET.tostring(model.getroot()) == (b / "perseverance/model.sdf").read_bytes()


def test_optical_raw_corruption():
    d = load(FOLDER / "trials/pair_vacuum_low_shifted_14-1.json.gz")
    optical(d)
    r = next(r for r in d["samples"] if r.get("curtain_fault") == "curtain_range")
    r["curtain"]["ranges"][N // 2] = None
    with pytest.raises(ValueError):
        optical(d)


def test_tag_cannot_silently_disappear():
    d = load(FOLDER / "trials/tag_vacuum_both_missing-1.json.gz")
    validate_tag(d)
    r = next(r for r in d["samples"] if r.get("tag_fault") == "tag_range")
    r["tag_fault"] = None
    with pytest.raises(ValueError):
        validate_tag(d)


def test_exposure_uses_fixture_not_corrupt_shape():
    d = load(FOLDER / "trials/pair_vacuum_low_shifted_14-1.json.gz")
    result = evaluate(d)["items"][1]
    assert result["target_m"] < 1 < result["collision_m"] and not result["starts"]
    edited = deepcopy(d)
    edited["placements"][0]["x"] += 1.6
    with pytest.raises(ValueError):
        evaluate(edited)


def test_tag_timeout_after_braking_is_not_a_trigger():
    d = load(FOLDER / "trials/tag_rover_loss-1.json.gz")
    assert not d["complete"]
    assert validate_tag(d) == {"verified": False, "first_trip_phase": "braking"}
    d["complete"] = True
    with pytest.raises(ValueError, match="did not initiate"):
        validate_tag(d)


@pytest.mark.parametrize(
    "filename, host, sim",
    [("tag_rover_loss-2", True, False), ("tag_vacuum_loss-1", False, True)],
)
def test_tag_trip_clocks_and_rest(filename, host, sim):
    d = load(FOLDER / f"trials/{filename}.json.gz")
    observed = evaluate(d)["tag_intervention"]
    assert observed["verified"]
    assert observed["host_expired"] is host and observed["sim_expired"] is sim
    assert observed["sim_rest_ms"] > 0 and observed["travel_mm"] > 0


@pytest.mark.parametrize("missing", ["motion", "zero", "cause", "rest"])
def test_tag_intervention_needs_motion_and_response(missing):
    d = load(FOLDER / "trials/tag_vacuum_loss-1.json.gz")
    if missing == "motion":
        next(r for r in d["samples"] if r["tripped"])["moved"] = None
    elif missing == "zero":
        d["output"] = [o for o in d["output"] if o[1]]
    elif missing == "cause":
        for r in d["samples"]:
            if r["phase"] == "braking":
                r["trip_observation"] = "sample_overdue_at_trip"
    else:
        d["samples"] = [r for r in d["samples"] if r["phase"] != "rest"]
    with pytest.raises(ValueError):
        validate_tag(d)
