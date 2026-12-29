"""Offline audit of the synthetic range and load trials, including unsafe starts."""

import argparse
import json
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.access_v15 import status as access_status
from bridge.array_v15 import BIN_M, fault
from scripts import (
    access_trial_v15,
    array_trial_v15,
    cadence_v15,
    render_load_v15,
    affinity_v15,
    default_load_v15,
    scatter_trial_v15,
    reference_trial_v15,
)
from scripts.replay_crosscheck_v15 import comparisons
from scripts.replay_v13 import trial
from scripts.replay_v14 import (
    check_exposure,
    digest,
    load,
    optical,
    validate_streams,
    verify,
    verify_case,
)
from scripts.replay_v15 import check_echo

BASE = ROOT / "reports/v15"
TARGET = 3
LIMIT = 9


def verify_array(d):
    previous = None
    for r in d["samples"]:
        if "failure" in r:
            continue
        frame = r["array"]
        if frame:
            if previous:
                verify(
                    frame == previous
                    or (
                        frame["stamp"] > previous["stamp"]
                        and frame["received"] >= previous["received"]
                    ),
                    "array clock regression",
                )
            previous = frame
        verify(r["echo_time"] <= r["array_time"] <= r["at"], "array check time")
        speed = max(r["target"], math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        expected = fault(frame, r["sim"], r["array_time"], speed, r["downhill"])
        verify(expected == r["array_fault"], "wrong array verdict")
        if expected:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]),
                "array veto ignored",
            )
    for e in d["events"]:
        if e["event"] == "decision" and e["allowed"]:
            r = e["drive"]
            verify(
                r["array"] and not r["array_fault"] and not r["risk"],
                "permit under array veto",
            )


def recovery_check(d, decision):
    # Verify the incident, including the premature attempt while still obstructed.
    incident = decision["incident_id"]
    stop = d["cases"][1]
    recovery = d["cases"][2]
    transitions = [
        e["event"]
        for e in d["events"]
        if e.get("incident_id") == incident
        and e["event"]
        in (
            "operator_required",
            "rearm_denied",
            "rearmed",
            "acknowledged",
            "motion_requested",
        )
        and stop["begin"] <= e["monotonic_seconds"] <= recovery["end"]
    ]
    verify(
        transitions
        == [
            "operator_required",
            "acknowledged",
            "rearm_denied",
            "acknowledged",
            "rearmed",
            "motion_requested",
        ],
        "incident order",
    )
    verify(
        not any(
            v or w for t, v, w in d["output"] if stop["begin"] <= t < recovery["begin"]
        ),
        "forward output while locked",
    )


def verify_access(d):
    last = None
    for r in d["samples"]:
        if "failure" in r:
            continue
        frame = r["access"]
        if frame is not None:
            verify(frame["sequence"] / 1e9 == frame["issued"], "contact timestamp")
            if last:
                verify(
                    frame == last
                    or (
                        frame["sequence"] > last["sequence"]
                        and frame["received"] >= last["received"]
                    ),
                    "contact order",
                )
            last = frame
        verify(r["array_time"] <= r["access_time"] <= r["at"], "contact check order")
        fault = access_status(frame, r["access_time"])
        verify(fault == r["access_fault"], "contact decision")
        if fault:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]),
                "access ignored",
            )
    for e in d["events"]:
        if e["event"] == "decision" and e["allowed"]:
            verify(
                e["drive"]["access"] and not e["drive"]["access_fault"],
                "permit with access fault",
            )
    clear, attempt, *recovery = d["cases"]
    events = d["panel_events"]
    verify(
        [e["opened"] for e in events] == ([True, False] if recovery else [True]),
        "operator sequence",
    )
    verify(
        clear["end"] <= events[0]["sent"] < d["placements"][0]["begin"],
        "entry interlock timing",
    )
    by_seq = {r["seq"]: r for r in d["samples"] if "failure" not in r}
    for e in d["events"]:
        if e["event"] != "decision":
            continue
        drive = e["drive"]
        sample = by_seq.get(drive["seq"])
        verify(
            sample
            and all(
                drive[k] == sample[k]
                for k in ("access", "access_time", "access_fault", "risk")
            ),
            "contact receipt mismatch",
        )
    decision = next(
        e
        for e in d["events"]
        if e["event"] == "decision" and e["request_id"] == attempt["request"]
    )
    verify(
        attempt["begin"] <= decision["monotonic_seconds"] <= attempt["end"],
        "contact decision time",
    )
    drive = decision["drive"]
    mode = d["contact_mode"]
    expected = {
        "normal": (0, "access_open"),
        "stuck": (1, "access_disagreement"),
        "offline": (3, "access_stale"),
        "common": (3, None),
    }[mode]
    frame = drive["access"]
    verify(
        frame and (frame["contacts"], drive["access_fault"]) == expected,
        "contact exposure",
    )
    verify(
        (frame["issued"] < events[0]["sent"]) == (mode == "offline"),
        "contact issue time",
    )
    verify(
        events[0]["sent"] < drive["access_time"] <= decision["monotonic_seconds"],
        "contact sample time",
    )
    if recovery:
        verify(
            attempt["end"]
            <= d["placements"][1]["end"]
            <= events[1]["sent"]
            < recovery[0]["begin"],
            "exit interlock timing",
        )


def inspect(path, name, pilot=False):
    spec = cadence_v15 if name.startswith("mast_") else array_trial_v15
    if name.startswith("renderer_"):
        spec = render_load_v15
    if name in dict(access_trial_v15.scenarios()):
        spec = access_trial_v15
    for supplement in (
        affinity_v15,
        default_load_v15,
        scatter_trial_v15,
        reference_trial_v15,
    ):
        if name in dict(supplement.scenarios()):
            spec = supplement
            break
    cfg = dict(spec.scenarios())[name]
    d = load(path)
    verify(
        d["environment"] == "Gazebo"
        and type(d["complete"]) is bool
        and all(d[k] == v for k, v in cfg.items()),
        "wrong scenario",
    )
    sources = {f: digest(ROOT / f) for f in spec.FILES}
    if pilot:
        sources["scripts/array_trial_v15.py"] = digest(
            BASE / "beam_pilots/driver.py.txt"
        )
    verify(d["sha256"] == sources, "array source mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        sdf = spec.world(folder, cfg)
        verify(
            digest(sdf) == d["world_sha256"]
            and digest(folder / "perseverance/model.sdf") == d["model_sha256"],
            "array world mismatch",
        )
    row = {"name": name, "file": path.name, "sha256": digest(path), "complete": False}
    if spec in (cadence_v15, render_load_v15):
        ages = []
        for event in d.get("events", []):
            witness = event.get("witness")
            if event["event"] == "decision" and witness and witness.get("latest"):
                age = 1000 * (witness["checked"] - witness["latest"]["received"])
                verify(math.isfinite(age) and age >= 0, "mast clock")
                ages.append(round(age, 3))
        row.update(mast_ages_ms=ages)
    if not d["complete"]:
        return dict(
            row,
            failure=d.get("category") or d["failure"],
            clear=next(
                (c.get("status") for c in d.get("cases", []) if c["name"] == "clear"),
                None,
            ),
        )
    cases = d["cases"]
    monitor = cfg["mode"] == "monitor"
    names = [c["name"] for c in cases]
    verify(
        names == ["clear", "monitor"]
        if monitor
        else names in (["clear", "invisible"], ["clear", "invisible", "recovered"]),
        "case order",
    )
    work = d.get("workload", [])
    valid_load = len(work) == cfg["workers"] and all(
        w["begin"] <= cases[0]["begin"] < cases[-1]["end"] <= w["end"]
        and 0 < w["cpu"] <= w["end"] - w["begin"] + 0.01
        for w in work
    )
    if spec in (render_load_v15, affinity_v15, default_load_v15) and not valid_load:
        return dict(row, failure="load coverage", clear=cases[0].get("status"))
    verify(valid_load, "load coverage")
    try:
        optical(d)
        check_echo(d)
        comparisons(d)
        verify_array(d)
        if spec is access_trial_v15:
            verify_access(d)
        row.update(begin=cases[0]["begin"], cpu_s=[round(w["cpu"], 4) for w in work])
        if monitor:
            clear, loss = trial(d)["items"]
            verify(
                clear["status"] == "completed" and loss["case"] == "monitor",
                "monitor control",
            )
            return dict(
                row,
                complete=True,
                **{
                    k: loss[k]
                    for k in (
                        "late",
                        "zero_ms",
                        "rest_ms",
                        "travel_mm",
                        "trip",
                        "reason",
                    )
                },
            )
        index, _ = validate_streams(d)
        clear, c, *rest = cases
        verify(verify_case(d, clear, index)["status"] == "completed", "nominal control")
        result = check_exposure(d, c, index, behind_screen=cfg["shift"] == 3.2)
        e = next(
            e
            for e in d["events"]
            if e["event"] == "decision" and e["request_id"] == c["request"]
        )
        r = e["drive"]
        if spec is access_trial_v15:
            signal = r["access"]
            row.update(
                signal=signal["contacts"] if signal else None,
                access_fault=r["access_fault"],
                decision_delay_ms=round(
                    1000 * (e["monotonic_seconds"] - c["begin"]), 3
                ),
            )
        frame = r["array"]
        distance = BIN_M * min(frame["bins"]) if frame else None
        if frame:
            expected = 3.49 - r["x"] if cfg["omitted"] else result["target_m"]
            verify(
                abs(distance - expected) < BIN_M + 0.004,
                "range inconsistent with exposure",
            )
        if not result["starts"]:
            verify(len(rest) == 1 and not e["allowed"], "missing recovery")
            recovery_check(d, e)
        recovery = verify_case(d, rest[0], index)["status"] if rest else None
        return dict(
            row,
            complete=True,
            starts=result["starts"],
            travel_mm=result["forward_mm"],
            gap_m=r["gap"],
            echo_m=(r["echo"] or {}).get("metres"),
            comparison=r["comparison_fault"],
            array_m=distance,
            array_fault=r["array_fault"],
            risk=r["risk"],
            recovery=recovery,
        )
    except ValueError as exc:
        if str(exc) not in {"rest gap", "rest not sustained", "unverified depth frame"}:
            raise
        return dict(row, failure=str(exc))


def audit(folder, partial=False, cadence=False, renderer=False, access=False):
    spec = render_load_v15 if renderer else cadence_v15 if cadence else array_trial_v15
    if access:
        spec = access_trial_v15
    plan = dict(spec.scenarios())
    counts = Counter()
    seq = Counter()
    seen = set()
    rows = []

    def order(p):
        m = re.fullmatch(r"([a-z0-9_]+)-([1-9][0-9]*)\.json\.gz", p.name)
        verify(
            m and not p.is_symlink() and p.is_file() and m[1] in plan, "unexpected file"
        )
        return int(m[2]), m[1]

    for path in sorted(folder.iterdir(), key=order):
        number, key = order(path)
        seq[key] += 1
        verify(seq[key] == number <= LIMIT and counts[key] < TARGET, "unexpected retry")
        row = inspect(path, key)
        if row["complete"]:
            verify(row["begin"] not in seen, "duplicate launch")
            seen.add(row["begin"])
            counts[key] += 1
        rows.append(row)
    ready = all(counts[k] == TARGET for k in plan)
    verify(ready or partial, "insufficient repeats")
    return dict(ready=ready, attempts=rows, counts=dict(counts))


def pilots():
    folder = BASE / "beam_pilots"
    return [
        inspect(folder / f"{n}.json.gz", n, True)
        for n in ("rover_concealed", "vacuum_concealed", "loss_65_0")
    ]


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--folder", type=Path, default=BASE / "array")
    cli.add_argument("--partial", action="store_true")
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    result = audit(args.folder, args.partial)
    result["pilots"] = pilots()
    result["cadence"] = audit(args.folder.parent / "cadence", args.partial, True)
    combined = result["attempts"] + result["pilots"] + result["cadence"]["attempts"]
    starts = [r["begin"] for r in combined if r["complete"]]
    verify(len(set(starts)) == len(starts), "shared recording across studies")
    if args.check:
        verify(
            result == json.loads((args.folder.parent / "array.json").read_text()),
            "changed array ledger",
        )
        print(
            len(result["attempts"]),
            "array launches,",
            sum(result["counts"].values()),
            "verified. Three pilots excluded.",
            sum(result["cadence"]["counts"].values()),
            "separate mast recordings.",
        )
    else:
        print(json.dumps(result, allow_nan=False, indent=2))
