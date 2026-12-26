"""Mutation tests use one archived, observed simulation world."""
from pathlib import Path
import pytest
from scripts.replay import read, check_fixture, replay_request, verify_world

TRACE = Path(__file__).resolve().parents[1] / "reports/v6/worlds/708-1.json"


def test_replay_known_failure_and_protected_control():
    assert len(verify_world(TRACE)) == 4
    rows = read(TRACE)["cases"]
    assert rows[4]["decision"]["reason"] == "navcam_frame_replayed"
    assert rows[5]["nonzero"] > 0


@pytest.mark.parametrize("fault", ["health", "range", "stamp", "allow", "command", "order", "image"])
def test_replay_disagrees_with_corrupt_input_or_outcome(fault):
    data = read(TRACE)
    row = data["cases"][4]
    if fault == "health":
        row["sample"]["imu_at"] = None
    if fault == "range":
        row["sample"]["lidar_min_m"] = .5
    if fault == "stamp":
        row["sample"]["navcam_at"] = 0
    if fault == "allow":
        row["decision"]["allowed"] = True
    if fault == "command":
        row["observed"][0][0] = 0.04
    if fault == "order":
        row["decision"]["sequence"] += 100
    if fault == "image":
        row["sample"]["navcam_digest"] = "0" * 64
    with pytest.raises(ValueError):
        replay_request(row, data["events"])


def test_randomized_fixture_is_checked_separately():
    data = read(TRACE)
    row = data["cases"][0]
    row["angle"] += .1
    with pytest.raises(ValueError):
        check_fixture(data["seed"], row)


@pytest.mark.parametrize("field", ["incident_id", "expires_at", "sequence"])
def test_unmatched_handoff_or_missing_sequence_fails(field):
    from scripts.replay import check_sequence

    data = read(TRACE)
    ack = next(e for e in data["events"] if e["event"] == "acknowledged")
    ack[field] = 0
    with pytest.raises(ValueError):
        check_sequence(data)
