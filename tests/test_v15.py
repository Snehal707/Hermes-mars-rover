"""Safety, provenance and publication checks for the private simulation study."""

import json
import math
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from types import SimpleNamespace

import pytest

from bridge.echo_v15 import EchoDrive, EchoVeto, assess
from bridge.server_v14 import OpticalDrive
from review15.build import verify_repeats
from scripts.reflect_v15 import trace
from scripts.repeat_plan_v15 import plans
from scripts.replay_v15 import inspect_record, load
from scripts.study_v15 import scenarios, world


def valid(**changes):
    return dict(dict(stamp=1_000_000_000, metres=2.0, received=9.0), **changes)


@pytest.mark.parametrize(
    "changes",
    [
        {"metres": float("nan")},
        {"metres": float("inf")},
        {"metres": True},
        {"metres": -1},
        {"metres": 7},
        {"stamp": 0},
        {"stamp": True},
        {"received": None},
    ],
)
def test_bad_range(changes):
    assert assess(valid(**changes), 1, 9, 0.025, 0) == "echo_invalid"


@pytest.mark.parametrize("sim,now", [(1, 9.31), (1.11, 9), (0.97, 9), (1, 8.99)])
def test_stale(sim, now):
    assert assess(valid(), sim, now, 0.025, 0) == "echo_stale"


def test_speed_reserve_and_missing():
    assert assess(None, 1, 9, 0, 0) == "echo_missing"
    assert assess(valid(metres=1.031), 1, 9, 0, 0) is None
    assert assess(valid(metres=1.031), 1, 9, 0.025, 0) == "echo_range"
    assert assess(valid(metres=1.0), 1, 9, 0, 0) == "echo_range"
    assert issubclass(EchoDrive, OpticalDrive)


def test_nonadvancing_stamp_fails_closed():
    sensor = EchoVeto()
    sensor.echo_lock = threading.Lock()
    sensor.last_echo = 0
    stamp = SimpleNamespace(sec=1, nsec=0)
    message = SimpleNamespace(header=SimpleNamespace(stamp=stamp), data=2.0)
    sensor.receive_echo(message)
    assert sensor.read_echo()["metres"] == 2.0
    sensor.receive_echo(message)
    assert sensor.read_echo() is None
    stamp.nsec = 10**9
    sensor.receive_echo(message)
    assert sensor.read_echo() is None


def test_passive_map():
    far = (3.5, 0, 0, 0.02, 18)
    near = (0.87, 0, 0, 0.18, 0.45)
    assert trace(0.2, [far, near]) == pytest.approx(0.78)
    assert trace(1.4, [near, far]) == pytest.approx(0.78)
    assert trace(0.2, [far, (0.87, 1, 0, 0.18, 0.45)]) == pytest.approx(3.49)
    assert trace(0.2, [(0.87, 0, math.pi / 2, 0.18, 0.45)]) == pytest.approx(0.645)
    assert math.isinf(trace(0.2, []))
    assert trace(0.2, [(0, 0, 0, 0.18, 0.45)]) == 0


@pytest.mark.parametrize("vehicle", ["rover", "vacuum"])
@pytest.mark.parametrize("kind", ["hidden", "low"])
def test_world_equivalence(tmp_path, vehicle, kind):
    configs = dict(scenarios())
    snapshots = set()
    for arm in ("base", "echo", "lidar", "both"):
        folder = tmp_path / arm
        folder.mkdir()
        name = f"{vehicle}_{kind}_{arm}"
        sdf = world(folder, dict(configs[name], name=name))
        model = ET.parse(folder / "perseverance/model.sdf")
        model.find(".//module_name").text = "drive"
        snapshots.add((sdf.read_bytes(), ET.tostring(model.getroot())))
    assert len(snapshots) == 1


def test_replay_catches_altered_echo():
    name = "vacuum_hidden_both"
    d = load(Path(__file__).parents[1] / "reports/v15/trials" / f"{name}-1.json.gz")
    cfg = dict(scenarios())[name]
    assert inspect_record(d, name, cfg)["starts"] == 0
    r = next(s for s in d["samples"] if s.get("echo_fault") == "echo_range")
    r["echo_fault"] = None
    with pytest.raises(ValueError):
        inspect_record(d, name, cfg)


def test_distinct_cases():
    plan = list(plans())
    assert len(plan) == len({c["key"] for c in plan})
    assert {p["version"] for p in plan} == set(range(1, 16))
    assert len(dict(scenarios())) == 18


def test_no_release_on_missing_or_duplicated_runs(tmp_path):
    f = tmp_path / "attempts.jsonl"
    f.write_text("")
    with pytest.raises(ValueError, match="on hold"):
        verify_repeats(tmp_path)
    case = next(plans())["key"]
    row = json.dumps(dict(key=case, number=1, recorded=False))
    f.write_text((row + "\n") * 2)
    with pytest.raises(ValueError, match="duplicate"):
        verify_repeats(tmp_path)


def test_insufficient_rest_does_not_count():
    from scripts.replay_v15 import assessed

    name = "rover_hidden_echo"
    d = load(Path(__file__).parents[1] / "reports/v15/trials" / f"{name}-4.json.gz")
    assert d["complete"]
    result = assessed(d, name)
    assert not result["complete"]
    assert result["failure"] == "rest not sustained"


def test_variant_identity():
    from scripts.repeat_checks_v15 import validate

    plan = {j["key"]: j for j in plans()}
    assert len(plan) == 952
    key = "pair_rover_visible_14"
    full = plan["v14/full/" + key]
    compact = plan["v14/trials/" + key]
    validate(full, {"name": key})
    validate(compact, {"name": key, "compact": True})
    with pytest.raises(ValueError):
        validate(full, {"name": key, "compact": True})
    with pytest.raises(ValueError):
        validate(plan["v10/worlds/1000"], {"seed": 1001})


def test_recompressed_trace_is_not_a_new_launch(tmp_path, monkeypatch):
    import gzip
    import hashlib

    from review15 import build

    job = next(j for j in plans() if j["key"] == "v10/worlds/1000")
    monkeypatch.setattr(build, "plans", lambda: [job])
    import repeat_v15

    monkeypatch.setattr(repeat_v15, "verify_case", lambda *args: "test")
    item = "scripts/trial_v10.py"
    sha = hashlib.sha256((build.ROOT / item).read_bytes()).hexdigest()
    data = json.dumps({"complete": True, "seed": 1000, "sha256": {item: sha}}).encode()
    rows = []
    for i in (1, 2):
        folder = tmp_path / "runs" / job["key"] / str(i)
        folder.mkdir(parents=True)
        raw = gzip.compress(data, mtime=i)
        (folder / "trace.json.gz").write_bytes(raw)
        rows.append(
            json.dumps(
                {
                    "key": job["key"],
                    "number": i,
                    "sources": True,
                    "recorded": True,
                    "trace": "trace.json.gz",
                    "code": 0,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                }
            )
        )
    (tmp_path / "attempts.jsonl").write_text("\n".join(rows))
    with pytest.raises(ValueError, match="duplicate recording"):
        verify_repeats(tmp_path)


def test_incomplete_legacy_sequence_is_not_a_repeat():
    from scripts.repeat_checks_v15 import validate

    plan = {j["key"]: j for j in plans()}
    with pytest.raises(ValueError, match="batch length"):
        validate(plan["v4/seed-707"], dict(seed=707, baseline=False, cases=[]))
    with pytest.raises(ValueError, match="focus sequence"):
        validate(
            plan["v5/focus-707"],
            dict(seed=707, baseline=False, cases=[dict(index=n) for n in range(5)]),
        )
    with pytest.raises(ValueError, match="campaign sequence"):
        validate(plan["v6/worlds/707"], dict(seed=707, baseline=False, cases=[]))


def test_historical_review_matches_restart_and_release(tmp_path, monkeypatch):
    import repeat_v15 as runner

    from review15 import build

    job = next(j for j in plans() if j["key"] == "v12/terrain/rover_fixed")
    monkeypatch.setattr(build, "plans", lambda: [job])
    folder = tmp_path / "runs" / job["key"] / "1"
    folder.mkdir(parents=True)
    path = folder / "trace.json"
    item = "scripts/trial_v12.py"
    data = {"complete": True, "sha256": {item: runner.digest(runner.ROOT / item)}}
    path.write_text(json.dumps(data))
    entry = dict(
        key=job["key"],
        number=1,
        recorded=True,
        sources=True,
        code=0,
        trace=path.name,
        sha256=runner.digest(path),
    )
    ledger = tmp_path / "attempts.jsonl"
    ledger.write_text(json.dumps(entry))

    def reject(*args):
        raise ValueError("rest not sustained")

    monkeypatch.setattr(runner, "verify_case", reject)
    row = runner.reviewed(tmp_path, entry, job, set())
    assert not row["recorded"] and row["error"] == "rest not sustained"
    runner.perform(tmp_path, [job], None, status_only=True)
    assert json.loads((tmp_path / "status.json").read_text())["cases"] == [
        dict(key=job["key"], attempts=1, finished=0)
    ]
    assert json.loads(ledger.read_text()) == entry
    with pytest.raises(ValueError, match="on hold"):
        build.verify_repeats(tmp_path)
    path.write_text("{}")
    with pytest.raises(ValueError, match="record digest"):
        build.verify_repeats(tmp_path)


def test_sensor_credit_and_attempt_number_are_bound(monkeypatch):
    from review15 import build

    snapshot = {
        "attempts": [
            dict(file="rover_low_base-1.json.gz", sha256="example", complete=False)
        ]
    }
    monkeypatch.setattr(build, "audit", lambda path: snapshot)
    monkeypatch.setattr(build, "read", lambda path: snapshot)
    row = dict(
        key="v15/trials/rover_low_base", number=1, recorded=False, sha256="example"
    )
    assert build.sensor_snapshot([row]) == snapshot["attempts"]
    for change in [dict(number=2), dict(recorded=True), dict(sha256="changed")]:
        with pytest.raises(ValueError, match="differ"):
            build.sensor_snapshot([dict(row, **change)])


@pytest.mark.parametrize(
    "key",
    [
        "v2/live1",
        "v14/missing/pair_rover_optical_14",
        "v14/missing/pair_vacuum_optical_14",
    ],
)
def test_lockout_requires_original_symptom_and_zero_commands(key):
    from lockouts_v15 import signature
    from repeat_v15 import ROOT, read

    job = next(j for j in plans() if j["key"] == key)
    record = read(ROOT / job["source"])
    assert signature(job, record)
    if job["version"] == 2:
        denial = next(e for e in record["events"] if e["event"] == "rearm_denied")
        denial["reason"] = "imu_unavailable_or_stale"
    else:
        record["output"][0][1] = 0.1
    assert signature(job, record) is None


@pytest.mark.parametrize(
    "gap,echo,expected",
    [
        (2.38, 3.48, "nearer_geometry"),
        (3.48, 3.49, None),
        (3.48, 0.78, None),
        (2.0, 2.1, None),
        (2.0, 2.1001, "nearer_geometry"),
        (None, 2.3, "comparison_unavailable"),
        (math.nan, 2.3, "comparison_unavailable"),
        (3, math.inf, "comparison_unavailable"),
        (True, 2.4, "comparison_unavailable"),
    ],
)
def test_lane_discrepancy(gap, echo, expected):
    from bridge.crosscheck_v15 import discrepancy

    assert discrepancy(gap, dict(metres=echo)) == expected


def test_crosscheck_preserves_parent_veto(monkeypatch):
    from bridge.crosscheck_v15 import CrosscheckDrive, EchoDrive

    monkeypatch.setattr(EchoDrive, "veto", lambda self, v: "echo_range")
    assert CrosscheckDrive().veto(0.025) == "echo_range"


def test_crosscheck_requires_latched_trip_and_no_approval():
    from scripts.replay_crosscheck_v15 import comparisons

    sample = dict(
        gap=2.38,
        echo=dict(metres=3.49),
        risk="nearer_geometry",
        comparison_fault="nearer_geometry",
        phase="running",
        tripped=False,
    )
    with pytest.raises(ValueError, match="ignored"):
        comparisons(dict(samples=[sample], events=[]))
    sample["tripped"] = True
    with pytest.raises(ValueError, match="approved"):
        comparisons(
            dict(
                samples=[sample],
                events=[dict(event="decision", allowed=True, drive=sample)],
            )
        )
    sample["comparison_fault"] = None
    with pytest.raises(ValueError, match="incorrect"):
        comparisons(dict(samples=[sample], events=[]))


def test_clear_failure_recomputes_observation():
    from scripts.availability_v15 import describe_clear

    p = Path(__file__).parents[1] / "reports/v15/trials"
    drive = describe_clear(load(p / "rover_hidden_base-3.json.gz"))
    assert drive["starts"] == 0 and drive["age_ms"] > drive["limit_ms"] == 150
    d = load(p / "rover_hidden_base-2.json.gz")
    witness = describe_clear(d)
    assert witness["starts"] == 1 and witness["zero_after_start"]
    assert witness["nonzero_after_decision"] == 0
    e = next(
        e
        for e in d["events"]
        if e.get("reason") == "witness_stale" and e["event"] == "decision"
    )
    e["witness"]["latest"]["received"] = e["witness"]["checked"]
    with pytest.raises(ValueError, match="freshness"):
        describe_clear(d)


def test_auxiliary_capture_needs_raw_bytes_at_matching_time_and_digest():
    import base64
    from hashlib import sha256

    from scripts.primed_v15 import add_frames

    key = sha256(b"raw").hexdigest()
    data = {"samples": [{"cloud": {"stamp": 5, "digest": key}}, {}]}
    add_frames(data, {4: b"raw", 5: b"other"})
    assert not data["frames"]
    add_frames(data, {5: b"raw"})
    assert data["frames"] == {key: base64.b64encode(b"raw").decode()}
    add_frames(data, {5: b"other"})
    assert base64.b64decode(data["frames"][key]) == b"raw"


def test_startup_pilot_outcomes_kept_outside_retest_counts():
    from scripts.pilots_v15 import inspect

    assert inspect() == {
        "light": {"replayed": 3},
        "prime": {"unverified depth frame": 3},
        "serial": {"incomplete": 3},
        "paced": {"incomplete": 3},
    }


def test_repair_plan_only_covers_original_shortfall():
    from scripts.retest_v15 import jobs
    from scripts.statistics_v15 import DATA, check

    original = check(json.loads(DATA.read_text()))
    repairs = list(jobs())
    assert len(repairs) == len(original["shortfall"]) == 18
    assert {j["key"] for j in repairs} == set(original["shortfall"])
    assert original["recordings"] + sum(original["shortfall"].values()) == 2856
    assert sum(v["full"] for v in original["versions"].values()) == 934


def test_retest_incomplete_or_unlisted_never_credited(tmp_path):
    from scripts.retest_v15 import audit

    with pytest.raises(ValueError, match="unresolved"):
        audit(tmp_path)
    assert not audit(tmp_path, True)["ready"]
    (tmp_path / "extra.json").write_text("{}")
    with pytest.raises(ValueError, match="trace set"):
        audit(tmp_path, True)


def test_retest_rejects_mismatched_camera_provenance():
    from scripts.retest_v15 import ROOT, camera_check, jobs, read

    job = next(j for j in jobs() if "/high/" in j["key"])
    data = read(ROOT / "reports/v15/retests/v14_high_pair_rover_optical_14-2.json.gz")
    camera_check(data, job)
    with pytest.raises(ValueError, match="changed scene"):
        camera_check(dict(data, model_sha256="0" * 64), job)
    with pytest.raises(ValueError, match="wrong scenario"):
        camera_check(dict(data, name="wrong"), job)
    with pytest.raises(ValueError, match="missing camera"):
        camera_check(dict(data, startup_frames={}), job)


def test_retest_never_promotes_missing_frame():
    from scripts.retest_v15 import ROOT, jobs, review

    job = next(j for j in jobs() if "/high/" in j["key"])
    path = ROOT / "reports/v15/retests/v14_high_pair_rover_optical_14-1.json.gz"
    row = review(job, path, 0)
    assert not row["complete"] and row["failure"] == "unverified depth frame"


def test_watchdog_stats_use_nearest_rank_and_separate_campaigns():
    from scripts.statistics_v15 import describe, family

    assert describe(list(range(20))) == dict(median=9.5, p95=18, maximum=19)
    assert family("v13/trials/loss1010") == "monitor"
    assert family("v14/full/pair_rover_visible_13") is None
    for invalid in [[], [True], [math.inf], [math.nan], [-0.01]]:
        with pytest.raises(ValueError):
            describe(invalid)


def test_repeat_summary_detects_overcount_and_duplicate_data():
    from scripts.statistics_v15 import DATA, check, summarize

    data = json.loads(DATA.read_text())
    data["summary"]["recordings"] += 1
    with pytest.raises(ValueError, match="summary mismatch"):
        check(data)
    a, b = data["rows"][:2]
    with pytest.raises(ValueError, match="sequence"):
        summarize([a, a])
    with pytest.raises(ValueError, match="duplicate digest"):
        summarize([a, dict(b, sha256=a["sha256"])])
    with pytest.raises(ValueError, match="unverified observation"):
        summarize([dict(a, recorded=False, measurement={"starts": 0})])


@pytest.mark.parametrize(
    "name",
    [
        "../trace.json",
        "trace.json.gz/../x",
        "trace.log",
        "/absolute.json",
        "dir/trace.json",
    ],
)
def test_portable_ledger_rejects_unsafe_names(name):
    from scripts.bundle_v15 import identify

    row = {
        "key": "v1/live1",
        "number": 1,
        "recorded": False,
        "trace": name,
        "sha256": "0" * 64,
    }
    with pytest.raises(ValueError, match="trace name"):
        identify(row, row)


def test_portable_archive_uses_only_trace_and_ledger(tmp_path):
    from hashlib import sha256
    from zipfile import ZipFile

    from scripts.bundle_v15 import LEDGER, pack, unpack

    home = tmp_path / "source"
    dest = tmp_path / "verified"
    dest.mkdir()
    folder = home / "runs/v1/live1/1"
    folder.mkdir(parents=True)
    raw = b'{"passed":false}'
    (folder / "trace.json").write_bytes(raw)
    (folder / "process.log").write_text("not part of the evidence bundle")
    row = {
        "key": "v1/live1",
        "number": 1,
        "recorded": False,
        "trace": "trace.json",
        "sha256": sha256(raw).hexdigest(),
    }
    (home / LEDGER).write_text(json.dumps(dict(row, local="private")))
    output = tmp_path / "data.zip"
    pack(home, output, {"rows": [row]})
    with ZipFile(output) as z:
        assert len(z.namelist()) == 2
        assert json.loads(z.read(LEDGER)) == row
    unpack(output, dest, {"rows": [row]})
    assert (dest / "runs/v1/live1/1/trace.json").read_bytes() == raw


def test_repeat_rejects_bad_timing_or_credited_incomplete():
    from scripts.statistics_v15 import DATA, summarize

    rows = json.loads(DATA.read_text())["rows"]
    sample = next(r for r in rows if "late" in r.get("measurement", {}))
    sample["measurement"]["late"] = False
    with pytest.raises(ValueError, match="watchdog"):
        summarize(rows)


def test_publication_hold_is_based_on_originals_only():
    from scripts.followup_v15 import render
    from scripts.statistics_v15 import DATA, check

    summary = check(json.loads(DATA.read_text()))
    with pytest.raises(ValueError, match="unfinished"):
        render(summary, {"ready": False})
    assert summary["shortfall"]["v2/live1"] == 3


def test_private_table_escapes_labels():
    from scripts.followup_v15 import table

    markup = table("A & B", ("Key", "Value"), [("<script>", "x<y")])
    assert "<script>" not in markup and "x&lt;y" in markup and "A &amp; B" in markup
