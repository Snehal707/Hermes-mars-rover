"""Mutations of recorded data must be caught without relying on the package hash."""
import pytest

from scripts.replay_v10 import FOLDER, crash, interrupted, perception, provenance, read


def world():
    return read(FOLDER/"worlds/1010-1.json")


def vision(mode):
    return read(FOLDER/f"perception/{mode}-851-1.json")


def test_proof_of_motion_and_exit():
    d = world()
    row = crash(d)
    assert row["late"] == 0 and 0 < row["zero_ms"] < row["rest_ms"] and row["renewals"] > 0
    d["exitcode"] = 0
    with pytest.raises(ValueError, match="bridge state"):
        crash(d)


def test_missing_clear_control_start():
    d = world()
    next(r for r in d["output"] if r[1])[1] = 0
    with pytest.raises(ValueError):
        crash(d)


def test_extra_renewal_reaches_drive():
    d = world()
    i = next(i for i, r in enumerate(d["output"]) if r[0] > d["start"])
    d["output"].insert(i, d["output"][i])
    with pytest.raises(ValueError, match="renewal"):
        crash(d)


def test_late_delivery_before_zero_is_scored():
    d = world()
    i = next(i for i, r in enumerate(d["output"]) if r[0] > d["kill"])
    d["output"].insert(i, [(d["output"][i][0]+d["kill"])/2, d["speed"], 0.])
    assert crash(d)["late"] == 1


def test_restart_after_zero_is_rejected():
    d = world()
    d["output"][-1][1] = d["speed"]
    with pytest.raises(ValueError, match="resumed"):
        crash(d)


def test_rest_must_persist():
    d = world()
    d["odom"][-1][-1] = .02
    with pytest.raises(ValueError, match="rest"):
        crash(d)


def test_early_exit_is_not_a_crash_result():
    d = read(FOLDER/"worlds/1020-1.json")
    assert interrupted(d, "1020-1.json")["forward"] == 1
    with pytest.raises(ValueError):
        crash(d)
    d["kill"] = d["start"] + .1
    with pytest.raises(ValueError, match="injection"):
        interrupted(d, "1020-1.json")


def test_source_or_scene_changed():
    d = world()
    d["model_sha256"] = "0"*64
    with pytest.raises(ValueError, match="scene"):
        provenance(d)
    del d["sha256"]["bridge/interlock_v10.py"]
    with pytest.raises(ValueError, match="source"):
        provenance(d)


def test_approval_needs_fresh_zone():
    d = world()
    event = next(e for e in d["events"] if e.get("allowed"))
    event["occupancy"]["received"] -= .51
    with pytest.raises(ValueError, match="occupancy"):
        crash(d)


def test_hidden_control_and_recovery():
    d = vision("hidden")
    assert [r["delivered"] for r in perception(d)] == [True, False, True]
    event = next(e for e in d["events"] if e["event"] == "decision" and not e["allowed"])
    event["occupancy"]["occupied"] = False
    with pytest.raises(ValueError, match="occupancy"):
        perception(d)


def test_no_publication_on_denial():
    d = vision("hidden")
    d["output"][d["cases"][1]["begin"]][1] = .04
    with pytest.raises(ValueError):
        perception(d)


def test_offset_is_a_failure_even_without_delivery():
    d = vision("offset")
    result = perception(d)[1]
    assert result["approved"] and not result["delivered"]
    d["model_x"] -= 2
    with pytest.raises(ValueError, match="fixture"):
        perception(d)


def test_unplugged_occupancy_keeps_startup_lock():
    d = vision("disconnected")
    assert not perception(d)[0]["delivered"]
    d["rearms"] = [["rearmed", None]]
    with pytest.raises(ValueError, match="rearm"):
        perception(d)


def test_intrusion_renewal_stays_upstream():
    d = vision("intrusion")
    result = perception(d)[1]
    assert result["late_renewals"] == 1 and result["late"] == 0
    assert result["rest_ms"] > result["zero_ms"] > 0


def test_unobserved_renewal_is_reported():
    d = read(FOLDER/"worlds/1094-1.json")
    assert 0 < crash(d)["missing_receipt_ms"] < 3
    d["monitor"].pop()
    with pytest.raises(ValueError, match="receipt"):
        crash(d)


def test_interior_gap_is_rejected():
    d = world()
    d["monitor"].pop(-2)
    with pytest.raises(ValueError, match="receipt"):
        crash(d)
