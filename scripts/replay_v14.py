"""Rebuild the v14 ledger offline from raw Gazebo recordings and archived v13 inputs."""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.curtain_v14 import assess, measure
from bridge.geometry_v11 import HULLS
from bridge.tag_v14 import risk as tag_risk
from scripts import bench_v14, compact_v14, settle_v14, tagged_v14, world_v14
from scripts.limits_v14 import bench_result, intrusion
from scripts.replay_v11 import (
    check_rest,
    fixed_measurements,
    fixed_trial,
    match,
    stationary,
)
from scripts.replay_v12 import completion, digest, load, verify
from scripts.replay_v13 import trial, validate_streams, verify_case

FOLDER = ROOT / "reports/v14"


def source(d, name, cfg):
    bench = name.startswith("bench_")
    build, files = (
        (bench_v14.world, bench_v14.FILES)
        if bench
        else (world_v14.world, world_v14.SOURCES)
    )
    if name.startswith("tag_"):
        build, files = tagged_v14.world, tagged_v14.SOURCES
    if d.get("extended"):
        verify(bench and d["extended"] is True, "unexpected extended observation")
        files = settle_v14.FILES
        if d.get("extra_from"):
            rest = [r for r in d["samples"] if r["seq"] >= d["extra_from"]]
            verify(
                rest
                and rest[-1]["sim"] - rest[0]["sim"] >= 0.5
                and len(rest) == rest[-1]["seq"] - d["extra_from"] + 1
                and all(
                    r["phase"] == "rest" and stationary(r) and not r["target"]
                    for r in rest
                ),
                "extended rest mismatch",
            )
        else:
            verify(not d["complete"], "missing extra observation")
    if d.get("compact"):
        verify(not bench and d["compact"] is True, "unexpected camera variant")
        files = files + [compact_v14.EXTRA]
        build = compact_v14.world
        cfg = dict(cfg, name=name, compact=True)
    verify(
        d["name"] == name
        and d["environment"] == "Gazebo"
        and type(d["complete"]) is bool,
        "trial identity",
    )
    verify(all(d[k] == v for k, v in cfg.items()), "allocation mismatch")
    verify(d["sha256"] == {k: digest(ROOT / k) for k in files}, "source changed")
    with TemporaryDirectory() as temp:
        path = build(Path(temp), cfg)
        verify(
            digest(path) == d["world_sha256"]
            and digest(Path(temp) / "perseverance/model.sdf") == d["model_sha256"],
            "generated world differs",
        )


def optical(d):
    last = None
    for r in d["samples"]:
        if "failure" in r:
            continue
        scan = r["curtain"]
        at = r["curtain_time"]
        verify(r["envelope"]["at"] <= at <= r["at"], "optical receipt time")
        if scan:
            if last:
                verify(
                    scan == last
                    or (
                        scan["stamp"] > last["stamp"]
                        and scan["received"] >= last["received"]
                    ),
                    "optical regression",
                )
            last = scan
        gap = measure(d["profile"], scan)
        speed = max(r["target"], math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        fault = assess(scan, gap, r["sim"], at, speed, r["downhill"])
        verify(
            gap == r["curtain_gap"] and fault == r["curtain_fault"],
            "optical measurement mismatch",
        )
        if fault:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]),
                "ignored optical veto",
            )
    for e in d["events"]:
        if e["event"] == "decision" and e["allowed"]:
            r = e["drive"]
            verify(
                not r["curtain_fault"] and r["curtain_gap"] is not None, "blind permit"
            )


def exposure(d, c, index):
    """Score the rendered fixture against commanded placement, never corrupt collision x."""
    return check_exposure(d, c, index, behind_screen=False)


def check_exposure(d, c, index, *, behind_screen):
    p = d["placements"][0]
    verify(
        p["gap"] == 0.78 and p["y"] == 0 and p["begin"] <= p["end"] < c["begin"],
        "placement",
    )
    rows = [r for r in index.values() if c["begin"] <= r["at"] <= c["end"]]
    events = [e for e in d["events"] if e["request_id"] == c["request"]]
    first, finish = events[0], events[-1]
    verify(
        c["speed"] == first["linear"] == d["speed"]
        and first["angular"] == c["angular"] == 0
        and first["event"] == "motion_requested"
        and first["duration"] == 0.6
        and c["begin"]
        <= first["monotonic_seconds"]
        <= finish["monotonic_seconds"]
        <= c["end"]
        and finish["event"] == "motion_finished"
        and finish["status"] == c["status"]
        and finish.get("reason") == c["reason"],
        "test request",
    )
    decisions = [e for e in events if e["event"] == "decision"]
    event = decisions[0]
    r = event["drive"]
    match(r, index)
    target = p["x"] - 0.09 - HULLS[d["profile"]][0] - r["x"]
    shifted = d["kind"] in ("optical", "low_shifted", "both_missing")
    expected_gap = target + (1.6 if shifted else 0)
    if behind_screen:
        verify(d["shift"] == 3.2 and shifted, "wrong concealed scene")
        expected_gap = 3.49 - r["x"]
    verify(
        abs(target - 0.78) < 0.003
        and abs(r["gap"] - expected_gap) < 0.003,
        "fixture/sensor geometry",
    )
    out = [(t, v) for t, v, _ in d["output"] if c["begin"] <= t <= c["end"]]
    starts = [t for t, v in out if v]
    approved = [e for e in decisions if e["allowed"]]
    if starts:
        verify(
            len(starts) == 1
            and approved
            and approved[0]["monotonic_seconds"] <= starts[0]
            and out[-1][1] == 0,
            "unaccounted motion",
        )
        driven = [r for r in rows if r["request"] == approved[0]["ticket"]]
        rest = check_rest(driven, driven[-1]["zero"])
        verify(
            any(
                q["phase"] == "running" and q["vx"] > 0.002 and min(q["wheels"]) > 0.002
                for q in driven
            )
            and all(stationary(q) for q in driven if q["seq"] >= rest["seq"]),
            "unverified exposure motion or rest",
        )
        if c["status"] == "completed":
            completion(d, finish, index, c["begin"])
    else:
        verify(
            not approved
            and c["latched"]
            and c["status"] == "hazard_stop"
            and rows
            and all(map(stationary, rows)),
            "unverified stationary denial",
        )
    return {
        "case": "exposure",
        "status": c["status"],
        "reason": c["reason"],
        "starts": len(starts),
        "target_m": target,
        "collision_m": r["gap"],
        "wide_m": r["envelope"].get("gap"),
        "fan": r["forecast"]["fault"],
        "optical_m": r.get("curtain_gap"),
        "optical_fault": r.get("curtain_fault"),
        "tag_m": (r.get("tag") or {}).get("metres"),
        "tag_fault": r.get("tag_fault"),
        "mast_m": event["lidar_min_m"],
        "lower_m": event["lower_min_m"],
        "depth_m": event["depth_min_m"],
        "forward_mm": round((max(q["x"] for q in rows) - rows[0]["x"]) * 1000, 4),
    }


def validate_tag(d):
    last = None
    for r in d["samples"]:
        if "failure" in r:
            continue
        frame = r["tag"]
        if frame:
            verify(
                not last
                or frame == last
                or (
                    frame["stamp"] > last["stamp"]
                    and frame["received"] >= last["received"]
                ),
                "tag regression",
            )
            last = frame
        speed = max(r["target"], math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        verify(r["curtain_time"] <= r["tag_time"] <= r["at"], "tag clock")
        fault = tag_risk(
            frame, d["profile"], r["sim"], r["tag_time"], speed, r["downhill"]
        )
        verify(fault == r["tag_fault"], "tag decision")
        if fault:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]),
                "tag not enforced",
            )
    for e in d["events"]:
        if e["event"] == "decision" and e["allowed"]:
            verify(e["drive"]["tag"] and not e["drive"]["tag_fault"], "tag permit")
    if d["kind"] == "loss":
        return tag_intervention(d)


def tag_intervention(d):
    """Only credit loss if the first trip preceded braking on the active ticket."""
    (case,) = d["cases"]
    begin, end = case["begin"], case["end"]
    rows = [r for r in d["samples"] if begin <= r["at"] <= end]
    first = next((r for r in rows if r["tripped"]), None)
    verify(first is not None and case["latched"], "no latched tag loss")
    ticket = first["request"]
    commands = [(t, v) for t, v, _ in d["output"] if begin <= t <= end]
    starts = [t for t, v in commands if v]
    verify(len(starts) == 1 and ticket, "missing tagged start")
    zero = next((t for t, v in commands if t > starts[0] and not v), None)
    driven = [r for r in rows if r["request"] == ticket]
    rest = check_rest(driven, driven[-1]["zero"])
    active = (
        first["phase"] == "running"
        and first["tag_fault"] == "tag_stale"
        and first["vx"] > 0.002
        and min(first["wheels"]) > 0.002
        and first["moved"] is not None
        and first["at"] >= first["moved"]
        and first["zero"] is None
        and zero is not None
        and starts[0] <= first["at"] <= driven[-1]["zero"] <= zero <= rest["received"]
        and any(
            r.get("trip_observation") == "tag_stale" and r["phase"] == "braking"
            for r in driven
            if first["seq"] < r["seq"] < rest["seq"]
        )
        and any(
            r["phase"] == "running" and not r["tag_fault"] and not r["tripped"]
            for r in driven
            if r["seq"] < first["seq"]
        )
    )
    if not active:
        verify(not d["complete"], "tag loss did not initiate moving stop")
        return {"verified": False, "first_trip_phase": first["phase"]}
    frame = first["tag"]
    sim_age = first["sim"] - frame["stamp"] / 1e9
    host_age = first["tag_time"] - frame["received"]
    verify(sim_age > 0.10 or host_age > 0.30, "tag was not overdue")
    return {
        "verified": True,
        "host_age_ms": round(host_age * 1000, 3),
        "sim_age_ms": round(sim_age * 1000, 3),
        "host_expired": host_age > 0.30,
        "sim_expired": sim_age > 0.10,
        "sim_rest_ms": round((rest["sim"] - first["sim"]) * 1000, 3),
        "travel_mm": round((rest["x"] - first["x"]) * 1000, 4),
    }


def evaluate(d):
    if d["name"].startswith("bench_"):
        result = bench_result(d, fixed_trial(d))
        return {"braking": result}
    if d.get("version", 14) == 14:
        optical(d)
    loss = validate_tag(d) if d["name"].startswith("tag_") else None
    if d["mode"] == "invisible":
        index, count = validate_streams(d)
        result = {
            "frames": count,
            "samples": len(index),
            "items": [
                exposure(d, c, index)
                if c["name"] == "invisible"
                else verify_case(d, c, index)
                for c in d["cases"]
            ],
        }
    else:
        result = trial(d)
    if loss is not None:
        result["tag_intervention"] = loss
    for item in result["items"]:
        if "first_m" in item:
            result["intrusion"] = intrusion(d, item)
    return result


def archived():
    rows = json.loads((ROOT / "reports/v13/audit.json").read_text())
    archive = {}
    for row in rows:
        if not row["complete"] or not row["name"].startswith("dynamic"):
            continue
        path = ROOT / "reports/v13/trials" / row["file"]
        verify(digest(path) == row["sha256"], "archived digest")
        d = load(path)
        item = trial(d)["items"][0]
        archive[row["file"]] = intrusion(d, item)
    verify(len(archive) == 50, "v13 cohort")
    return archive


def audit(folder=FOLDER / "trials", partial=False):
    specs = dict(bench_v14.conditions())
    specs.update(world_v14.scenarios())
    specs.update(tagged_v14.scenarios())
    results = []
    complete = set()
    for path in sorted(folder.glob("*.json.gz")):
        if partial and not path.stat().st_size:
            continue
        name, attempt = path.name.removesuffix(".json.gz").rsplit("-", 1)
        try:
            d = load(path)
            source(d, name, specs[name])
            row = dict(
                name=name,
                attempt=int(attempt),
                file=path.name,
                sha256=digest(path),
                complete=d["complete"],
                compact=d.get("compact", False),
                extended=d.get("extended", False),
                **specs[name],
            )
            if d["complete"]:
                verify(
                    (name, row["extended"]) not in complete,
                    "duplicate successful retry",
                )
                row.update(evaluate(d))
                complete.add((name, row["extended"]))
            else:
                row.update(
                    failure=d["failure"],
                    category=d.get("category"),
                    observed_starts=sum(v != 0 for _, v, _ in d.get("output", [])),
                    outcomes=[c.get("status") for c in d.get("cases", [])],
                )
                row["reasons"] = [c.get("reason") for c in d.get("cases", [])]
                # Never upgrade a teardown timeout into a completed world.
                # A closed motion record can still be inspected separately.
                if (
                    not name.startswith("bench_")
                    and d.get("failure") == "TimeoutExpired"
                    and d.get("cases")
                    and all(c.get("end") for c in d["cases"])
                ):
                    row["before_timeout"] = evaluate(d)
                if (
                    name.startswith("bench_")
                    and d.get("cases")
                    and d["cases"][-1].get("end")
                    and not d.get("category")
                ):
                    row["closed_measurements"] = bench_result(d, fixed_measurements(d))
            results.append(row)
        except Exception as e:
            raise ValueError(f"{path.name}: {e}") from e
    if not partial:
        verify(set(specs) == {r["name"] for r in results}, "missing condition")
        for r in results:
            if (
                not r["complete"]
                or not r["name"].startswith("pair_")
                or r["version"] != 14
            ):
                continue
            others = [
                q
                for q in results
                if q["complete"] and q["name"] == r["name"][:-2] + "13"
            ]
            verify(
                len(others) == 1 and r["compact"] == others[0]["compact"],
                "unmatched perception arms",
            )
        for name in specs:
            attempts = sorted(r["attempt"] for r in results if r["name"] == name)
            verify(attempts == list(range(1, len(attempts) + 1)), "missing attempt")
    return results


def pilots():
    rows = []
    for variant in ("missing", "high"):
        folder = FOLDER / "pilots" / variant
        for profile in HULLS:
            file = folder / f"pair_{profile}_optical_14-1.json.gz"
            d = load(file)
            expected = {n: digest(ROOT / n) for n in world_v14.SOURCES}
            expected["scripts/world_v14.py"] = digest(folder / "world_v14.py.txt")
            verify(
                expected == d["sha256"] and d["profile"] == profile, "pilot provenance"
            )
            if variant == "missing":
                verify(
                    not d["complete"]
                    and d["last_readiness_risk"] == "geometry_unavailable"
                    and not d["cases"]
                    and not any(v or w for _, v, w in d["output"]),
                    "pilot lock",
                )
            else:
                verify(evaluate(d)["items"][1]["starts"] == 0, "pilot denial")
            rows.append(
                {
                    "file": str(file.relative_to(FOLDER)),
                    "complete": d["complete"],
                    "sha256": digest(file),
                }
            )
    return rows


def summary(rows):
    results = [r for r in rows if r["complete"]]
    holds = [r["intrusion"] for r in results if r["name"].startswith("motion_")]
    braking = [r["braking"] for r in results if "braking" in r]
    controls = [
        i
        for r in results
        if r.get("version", 14) == 14 and r.get("kind") != "loss"
        for i in r.get("items", [])
        if i["case"] in ("nominal", "clear", "recovered", "slow", "beside")
    ]
    exposures = [
        i
        for r in results
        if r.get("version", 14) == 14
        for i in r.get("items", [])
        if i["case"] == "exposure"
    ]
    losses = [r["tag_intervention"] for r in results if "tag_intervention" in r]
    baseline = [
        i
        for r in results
        if r.get("version") == 13
        for i in r["items"]
        if i["case"] == "exposure"
    ]
    untagged = [
        i
        for r in results
        if r["name"].startswith("pair_") and r["version"] == 14
        for i in r["items"]
        if i["case"] == "exposure"
    ]
    tagged = [
        i
        for r in results
        if r["name"].startswith("tag_")
        for i in r["items"]
        if i["case"] == "exposure"
    ]
    return {
        "baseline_blocked": sum(not i["starts"] for i in baseline),
        "baseline_exposures": len(baseline),
        "untagged_blocked": sum(not i["starts"] for i in untagged),
        "untagged_exposures": len(untagged),
        "tagged_blocked": sum(not i["starts"] for i in tagged),
        "tagged_exposures": len(tagged),
        "tag_stops": sum(i["verified"] for i in losses),
        "tag_losses": len(losses),
        "attempts": len(rows),
        "completed": len(results),
        "distinct": len({r["name"] for r in results}),
        "incomplete": len(rows) - len(results),
        "outstanding": sorted({r["name"] for r in rows} - {r["name"] for r in results}),
        "exposure_starts": sum(i["starts"] for i in exposures),
        "exposures": len(exposures),
        "controls": len(controls),
        "confirmed": sum(i["status"] == "completed" for i in controls),
        "held": sum(i["min_m"] >= 1 for i in holds),
        "insertions": len(holds),
        "fixed": len(braking),
        "vetoes": sum(i["boundary"] for i in braking),
        "first_pass": sum(r["attempt"] == 1 for r in results),
        "fixed_held": sum(i["held"] for i in braking),
        "losses": dict(Counter(i["state"] for i in holds if i["min_m"] < 1)),
    }


def report():
    rows = audit()
    stats = summary(rows)
    verify(not stats["outstanding"], "missing completed condition")
    return {"attempts": rows, "summary": stats, "v13": archived(), "pilots": pilots()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    if args.partial:
        rows = audit(partial=True)
        print(len(rows), "attempts,", sum(r["complete"] for r in rows), "complete")
    else:
        data = report()
        file = FOLDER / "audit.json"
        if args.write:
            file.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        else:
            verify(data == json.loads(file.read_text()), "audit differs")
        print(len(data["attempts"]), "v14 attempts verified")
