"""Verify fixed-size studies, including failed controls and common-mode failures."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay_array_v15 import BASE, TARGET, inspect, load, verify
from run_probe_v15 import order, PLAN
from bridge.confirmed_v11 import review
from scripts import (
    default_load_v15,
    affinity_v15,
    scatter_trial_v15,
    reference_trial_v15,
)
from bridge.scatter_v15 import STEP, fault
from scripts.replay_v11 import match


def check_reference(d, decisions, frame):
    mode = d["injection"]
    cases = d["cases"]
    settings = d["settings"]
    verify(
        [m for t, m in settings] == ([mode, 0] if len(cases) == 3 else [mode]),
        "reference settings",
    )
    verify(
        cases[0]["end"] <= settings[0][0] < d["placements"][0]["begin"],
        "injection timing",
    )
    if len(cases) == 3:
        verify(
            cases[1]["end"]
            <= d["placements"][1]["end"]
            <= settings[1][0]
            < cases[2]["begin"],
            "restore timing",
        )
    logs = {}
    last = -1
    for stamp, setting, signal, ref, output in d["reference"]:
        verify(
            all(type(v) is int for v in (stamp, setting, signal, ref, output))
            and stamp > last
            and setting in (0, mode)
            and -1 <= signal < 600,
            "reference trace",
        )
        verify(
            ref == (-1 if setting == 1 else 75)
            and output == (signal if ref == 75 else -2),
            "reference response",
        )
        logs[stamp] = (setting, signal, ref, output)
        last = stamp
    for e in decisions:
        f = e["drive"]["point"]
        verify(f and f["stamp"] in logs, "missing reference response")
        setting, _, _, value = logs[f["stamp"]]
        verify(
            value == f["bin"]
            and setting == (mode if e["request_id"] == cases[1]["request"] else 0),
            "unmatched reference",
        )
    _, signal, ref, _ = logs[frame["stamp"]]
    return signal, ref


def point_evidence(d):
    previous = None
    index = {}
    for r in d["samples"]:
        index[r["seq"]] = r
        if "failure" in r:
            continue
        f = r["point"]
        if f is not None:
            verify(
                not previous
                or f == previous
                or (
                    f["stamp"] > previous["stamp"]
                    and f["received"] >= previous["received"]
                ),
                "point ordering",
            )
            previous = f
        verify(r["array_time"] <= r["point_time"] <= r["at"], "point clock")
        speed = max(r["target"], math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        reason = fault(f, r["sim"], r["point_time"], speed, r["downhill"])
        verify(reason == r["point_fault"], "wrong point verdict")
        if reason:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]),
                "point veto ignored",
            )
    decisions = [e for e in d["events"] if e["event"] == "decision"]
    for e in decisions:
        r = e["drive"]
        match(r, index)
        if e["allowed"]:
            verify(
                r["point"] and not r["point_fault"] and not r["risk"], "point approval"
            )
    c = d["cases"][1]
    event = next(e for e in decisions if e["request_id"] == c["request"])
    r = event["drive"]
    f = r["point"]
    verify(
        f and f["stamp"] / 1e9 >= d["placements"][0]["sim"],
        "missing post-placement measurement",
    )
    signal, ref = (
        check_reference(d, decisions, f) if "injection" in d else (f["bin"], None)
    )
    value = signal * STEP
    expected = 3.50 - r["x"] if d["drop_near"] or d.get("injection") else 0.87
    verify(expected - STEP - 0.003 <= value <= expected + 0.003, "point exposure")
    verify(c["begin"] <= event["monotonic_seconds"] <= c["end"], "decision clock")
    return dict(
        point_m=round(value, 2),
        reference_bin=ref,
        point_fault=r["point_fault"],
        decision_ms=round((event["monotonic_seconds"] - c["begin"]) * 1000, 3),
    )


def affinity_evidence(d):
    verify(
        d["observed_parent"] == d["simulation_mask"]
        and d["observed_workers"] == d["worker_masks"],
        "CPU placement",
    )
    excess = [
        round(1000 * (w["cpu"] - (w["end"] - w["begin"])), 3) for w in d["workload"]
    ]
    c = d["cases"][-1]
    e = next(
        e
        for e in d["events"]
        if e["event"] == "motion_finished" and e["request_id"] == c["request"]
    )
    receipt = e["drive"]
    match(receipt, {r["seq"]: r for r in d["samples"]})
    age = (e["monotonic_seconds"] - receipt["at"]) * 1000
    verify(age >= 0, "receipt time")
    return dict(
        cpu_excess_ms=excess,
        completion_age_ms=round(age, 3),
        last_phase=receipt["phase"],
    )


def unconfirmed(d):
    # The final event follows the stop sequence. Use the earlier lockout
    # timestamp when evaluating the observed freshness of the receipt.
    events = d.get("events", [])
    index = {r["seq"]: r for r in d.get("samples", [])}
    result = []
    for e in events:
        reason = "drive_completion_unconfirmed"
        if e["event"] != "motion_finished" or e.get("reason") != reason:
            continue
        c = next(c for c in d["cases"] if c.get("request") == e["request_id"])
        locks = [
            a["monotonic_seconds"]
            for a in events
            if a["event"] == "operator_required"
            and a.get("reason") == reason
            and c["begin"] <= a["monotonic_seconds"] <= e["monotonic_seconds"]
        ]
        verify(len(locks) == 1, "lockout timestamp")
        r = e["drive"]
        info = dict(case=c["name"], fault=review(r, locks[0], d["brake"]))
        if r:
            match(r, index)
            verify(r["at"] <= locks[0], "lockout before receipt")
            info.update(
                seq=r["seq"],
                phase=r["phase"],
                lock_age_ms=round(1000 * (locks[0] - r["at"]), 3),
                final_age_ms=round(1000 * (e["monotonic_seconds"] - r["at"]), 3),
            )
        result.append(info)
    return result


def audit(folder, spec, rounds, seen):
    expected = list(order(spec, rounds))
    verify(
        {p.name for p in folder.iterdir()}
        == {label + ".json.gz" for _, label in expected},
        "fixed roster",
    )
    counts = Counter()
    rows = []
    for key, label in expected:
        path = folder / (label + ".json.gz")
        verify(path.is_file() and not path.is_symlink(), "unsafe input path")
        row = inspect(path, key)
        d = load(path)
        if d.get("cases"):
            start = d["cases"][0]["begin"]
            verify(start not in seen, "duplicate observation")
            seen.add(start)
        if spec in (affinity_v15, default_load_v15):
            row.update(lockouts=unconfirmed(d))
        if row["complete"]:
            if spec in (affinity_v15, default_load_v15):
                row.update(affinity_evidence(d))
            else:
                row.update(point_evidence(d))
            counts[key] += 1
        rows.append(row)
    return dict(
        attempts=rows,
        counts={k: counts[k] for k, _ in spec.scenarios()},
        ready=all(counts[k] >= TARGET for k, _ in spec.scenarios()),
    )


def report(folder=BASE):
    seen = set()
    return {
        group: audit(folder / group, spec, PLAN[group][1], seen)
        for group, spec in (
            ("affinity", affinity_v15),
            ("default", default_load_v15),
            ("scatter", scatter_trial_v15),
            ("reference", reference_trial_v15),
        )
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--folder", type=Path, default=BASE)
    args = cli.parse_args()
    result = report(args.folder)
    if args.check:
        verify(
            result == json.loads((BASE / "probe.json").read_text()),
            "probe ledger mismatch",
        )
        for group, study in result.items():
            for key, count in sorted(study["counts"].items()):
                rows = [r for r in study["attempts"] if r["name"] == key]
                starts = sum(r["starts"] for r in rows if r["complete"])
                print(
                    f"{key} — {count}/{len(rows)} qualified, {starts} unsafe starts in qualified exposures"
                )
    else:
        print(json.dumps(result, indent=2, allow_nan=False))
