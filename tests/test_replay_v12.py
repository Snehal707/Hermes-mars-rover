"""The public replay must reject inconsistent local evidence, including apparently safe changes."""

import base64

import pytest

from scripts.replay_v12 import FOLDER, load, terrain_trial, loss_trial, source


def terrain(label):
    records = [load(path) for path in (FOLDER / "terrain").glob(label + "-*.json.gz")]
    (selected,) = [row for row in records if row["complete"]]
    return selected


def test_recovery_is_not_the_low_frame_rate_case():
    low = terrain_trial(terrain("rover_slow"))["cases"]
    slow = terrain_trial(terrain("rover_partial"))["cases"]
    assert low[0]["name"] == "camera_3hz" and not low[0]["control"]
    assert slow[-1]["name"] == "slow" and slow[-1]["control"]


def test_raw_depth_tamper():
    d = terrain("rover_edge")
    key = next(iter(d["frames"]))
    raw = bytearray(base64.b64decode(d["frames"][key]))
    raw[-4] ^= 1
    d["frames"][key] = base64.b64encode(raw).decode()
    with pytest.raises(ValueError, match="raw depth hash"):
        terrain_trial(d)


@pytest.mark.parametrize(
    "what", ["missing", "strips", "cap", "velocity", "lowered", "clock", "authority"]
)
def test_feedback_and_operator_tamper(what):
    d = terrain("rover_reserve")
    row = next(r for r in d["samples"] if r["phase"] == "running" and r.get("cloud"))
    if what == "missing":
        d["frames"].pop(row["cloud"]["digest"])
    elif what == "strips":
        row["cloud"]["strips"][0] = 0.125
    elif what == "cap":
        row["envelope"]["cap"] = 0.15
    elif what == "velocity":
        row["vx"] += 0.04
    elif what == "lowered":
        row["limit"] = 0.5
    elif what == "clock":
        row["at"] = 0
    else:
        next(e for e in d["events"] if e["event"] == "acknowledged")["expires_at"] = 0
    with pytest.raises(ValueError):
        terrain_trial(d)


def test_uncommanded_delivery():
    d = terrain("rover_reverse")
    d["output"].append([d["cases"][0]["end"] + 1, 0.025, 0])
    with pytest.raises(ValueError, match="outside commanded window"):
        terrain_trial(d)


@pytest.mark.parametrize("field", ["world_sha256", "model_sha256", "brake"])
def test_world_parameters_recomputed(field):
    d = terrain("rover_edge")
    d[field] = None
    with pytest.raises(ValueError):
        source(d, "terrain", "rover_edge")


def test_fixture_position_does_not_come_from_title():
    d = terrain("rover_late_1020")
    d["placements"][0]["x"] += 0.1
    with pytest.raises(ValueError, match="fixture discrepancy"):
        terrain_trial(d)


def test_breaches_are_visible():
    for profile in ("rover", "vacuum"):
        for request, inside in ((1000, True), (1020, False)):
            observed = terrain_trial(terrain(f"{profile}_late_{request}"))["cases"][0]
            assert observed["starts"] == 1
            assert (observed["gap_m"] < 1.0) == inside


def test_renewal_cannot_disguise_late_drive():
    seed = next(r for p in sorted((FOLDER / "loss").glob("1000-*.gz")) if (r := load(p))["complete"])
    assert loss_trial(seed)["late"] == 0
    seed["output"].append([seed["output"][-1][0] + 0.1, seed["speed"], 0])
    with pytest.raises(ValueError):
        loss_trial(seed)


@pytest.mark.parametrize("change", ["omit", "rename", "reply", "speed", "window"])
def test_failed_recovery_cannot_be_removed_or_relabelled(change):
    d = terrain("rover_offset")
    case = d["cases"][-1]
    assert case["name"] == "recovered" and case["status"] != "completed"
    if change == "omit":
        d["cases"].pop()
        d["output"] = [row for row in d["output"] if row[0] < case["begin"]]
    elif change == "rename":
        case["name"] = "edge"
    elif change == "reply":
        case["reason"] = None
    elif change == "speed":
        next(e for e in d["events"] if e["event"] == "motion_requested")["linear"] = 0.15
    else:
        case["end"] = case["begin"]
    message = {
        "omit": "incomplete scenario",
        "rename": "incomplete scenario",
        "window": "output outside commanded window",
    }.get(change, "drive receipt mismatch")
    with pytest.raises(ValueError, match=message):
        terrain_trial(d)
