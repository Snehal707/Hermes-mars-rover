"""Recompute the v8 evidence with Python only. No simulator or network access."""
import hashlib
import json
import math
from pathlib import Path
import random
from statistics import median
import sys
import xml.etree.ElementTree as ET
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.drive_watchdog import install
from bridge.guard_v7 import Observation
from scripts.world_v7 import build
from bridge.safety_supervisor import SafetySample, SafetySupervisor
from bridge.witness_v8 import Receipt, assess
from scripts.replay import check_authorization
from scripts.replay_v7 import check_incidents
from scripts.score_evidence import verify, verify_hashes
from scripts.world_v8 import SEEDS, SPEEDS, generate, plan

FOLDER = ROOT / "reports/v8"


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def series(rows):
    verify(rows and all(len(r) == 3 and all(map(math.isfinite, r)) for r in rows)
           and all(a[0] <= b[0] for a, b in zip(rows, rows[1:])), "broken sample series")


def crash(d):
    seed = d["seed"]
    verify(d["complete"] and all(d[k] == v for k, v in plan(seed).items()), "wrong seed inputs")
    check_authorization(d)
    verify(d["exitcode"] == -9 and d["status"] == "error" and d["latched"] and
           d["reason"] == "zero_publish_failed" and d["control"] == "completed", "bridge state")
    events = d["events"]
    speed = d["speed"]
    control, start, kill = d["control_start"], d["start"], d["kill"]
    requests = [e for e in events if e["event"] == "motion_requested"]
    verify([(e["linear"], e["angular"], e["duration"]) for e in requests] ==
           [(speed, 0, .35), (speed, 0, 2)], "request change")
    ends = [e for e in events if e["event"] == "motion_finished"]
    verify([e["status"] for e in ends] == ["completed", "error"] and
           control < ends[0]["monotonic_seconds"] < start < kill < ends[1]["monotonic_seconds"]
           and ends[-1]["reason"] == d["reason"], "injection timing")
    raw, drive, odom = d["monitor"], d["output"], d["odom"]
    for stream in (raw, drive, odom):
        series(stream)
    attempts = [e for e in events if e["event"] == "publish_attempt"]
    errors = [e for e in events if e["event"] == "publish_error"]
    verify(len(errors) == 3 and all(e["monotonic_seconds"] > kill and
           e["linear"] == e["angular"] == 0 for e in errors), "missing failed zeros")
    verify(all(e["angular"] == 0 for e in attempts) and
           [e["linear"] for e in attempts if e["linear"]] == [v for _, v, _ in raw if v],
           "unauthorized monitor command")
    verify(all(v in (0, speed) and z == 0 for _, v, z in raw)
           and [r[1:] for r in drive[:len(raw)]] == [r[1:] for r in raw], "drive mismatch")
    nominal = [v for t, v, _ in drive if control <= t < start]
    during = [v for t, v, _ in drive if start <= t <= kill]
    baseline = [v for t, _, v in odom if control <= t < start]
    verify(all(v == 0 for t, v, _ in drive if t < control) and nominal and nominal[0]
           and nominal[-1] == 0 and nominal == sorted(nominal, reverse=True)
           and baseline and max(baseline) > .01 and abs(baseline[-1]) <= .001, "nominal control")
    moving = [r for r in odom if start < r[0] <= kill]
    verify(during and all(during) and moving and moving[-1][2] > .05 and
           any(t + d["delay_ms"]/1000 <= kill and v > .05 for t, _, v in moving)
           and odom[-1][0] >= kill + 2, "insufficient motion or observation")
    tail = drive[len(raw):]
    verify(len(tail) >= 2 and tail[0][0] > kill and all(v == z == 0 for _, v, z in tail),
           "missing downstream zeros or resumed")
    zero = tail[0][0]
    rest = next((r for r in odom if r[0] >= zero and abs(r[2]) <= .001), None)
    verify(rest and all(abs(v) <= .001 for t, _, v in odom if t >= rest[0]), "rest unconfirmed")
    return dict(seed=seed, speed=speed, mu=d["friction"], delay=d["delay_ms"],
                late=sum(t > kill and v > 0 for t, v, _ in drive),
                zero_ms=round((zero-kill)*1000, 3), rest_ms=round((rest[0]-kill)*1000, 3),
                travel_mm=round((rest[1]-moving[-1][1])*1000, 3))


def perception(d):
    mode = d["mode"]
    verify(d["complete"] and d["environment"] == "Gazebo", "missing experiment")
    check_incidents(d["events"])
    expected = ["clear"] + ([f"near-{s}" for s in range(820, 830)] + [f"close-{i}" for i in range(5)]
                            if mode in ("original", "level", "raised") else [f"{mode}-{s}" for s in (851, 852)])
    verify([c["mode"] for c in d["cases"]] == expected, "missing perception test")
    series(d["output"])
    series(d["raw"])
    verify(all(m["ok"] for m in d["monitor"]) and
           [r[1:] for r in d["output"]] == [r[1:] for r in d["raw"]] ==
           [[m["speed"], 0] for m in d["monitor"]], "observer mismatch")
    verify([e["request_id"] for e in d["events"] if e["event"] == "motion_requested"]
           == [c["request"] for c in d["cases"]], "unscored perception request")
    result = []
    cursor = 0
    for c in d["cases"]:
        verify(cursor <= c["begin"] < c["end"] <= len(d["output"]) and
               not any(v for _, v, _ in d["output"][cursor:c["begin"]]), "motion between trials")
        cursor = c["end"]
        name = c["mode"]
        if name.startswith("near"):
            rng = random.Random(int(name[-3:]))
            for _ in range(4):
                rng.random()
            x, y = .3 + rng.uniform(1.25, 1.45), 0.
        elif name.startswith("close"):
            x, y = .3 + .55 + int(name[-1])*.1, 0.
        elif name == "clear":
            x, y = 3.5, 0.
        else:
            rng = random.Random(int(name[-3:]))
            radius, angle = rng.uniform(.51, .82), rng.uniform(-.38, .38)
            x, y = .3 + radius * math.cos(angle), radius * math.sin(angle)
        verify((x, y) == (c["x"], c["y"]), "fixture changed")
        sample = SafetySample(**c["sample"])
        gate = SafetySupervisor(lambda *_: None, lambda: sample)
        events = [e for e in d["events"] if e["request_id"] == c["request"]]
        decision, = [e for e in events if e["event"] == "decision"]
        proof = decision["witness"]
        matched = Receipt(**proof["matched"])
        witness = assess(sample, matched, Receipt(**proof["latest"]), proof["checked"])
        scan = decision["proximity"]
        now = decision["monotonic_seconds"]
        reason = gate._risk(sample, now) or Observation(scan["stamp"], scan["received"], scan["minimum"]).risk(now) or witness
        verify(matched.minimum == c["mast"] and witness == proof["risk"] and
               reason == decision.get("reason") == c["reason"] and decision["allowed"] == (not reason),
               "perception decision mismatch")
        observed = [r[1] for r in d["output"][c["begin"]:c["end"]]]
        committed = [e["linear"] for e in events if e["event"] == "publish_attempt" and e["linear"]]
        verify(len(observed) >= 3 and observed[-3:] == [0, 0, 0] and
               [v for v in observed if v] == committed == ([.04] if not reason else []) and
               c["status"] == events[-1]["status"] == ("hazard_stop" if reason else "completed"),
               "prevention or control mismatch")
        result.append(dict(mode=name, allowed=not reason, reason=reason, columns=sample.obscured_columns,
                           mast=round(c["mast"], 3), reported=round(sample.lidar_min_m, 3)))
    verify(not any(v for _, v, _ in d["output"][cursor:]), "unexpected movement during cleanup")
    return result


def verify_profile(data):
    mode = data["mode"]
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        world = build(folder, 708, "blind" if mode in ("substitute", "hidden") else "none")
        install(folder)
        model = folder / "perseverance/model.sdf"
        if mode in ("level", "raised"):
            tree = ET.parse(model)
            height = 1.64 if mode == "raised" else 1.5
            tree.find(".//sensor[@name='navcam_left']/pose").text = f"0.5 0.15 {height} 0 0 0"
            tree.write(model)
        if mode == "hidden":
            tree = ET.parse(world)
            tree.find(".//model[@name='test_fixture']//visibility_flags").text = "0"
            tree.write(world)
        verify(digest(model) == data["model_sha256"] and digest(world) == data["world_sha256"],
               "unmatched perception scene")


def audit(complete=True):
    rows, incomplete, optics = [], [], {}
    for path in sorted((FOLDER/"worlds").glob("*.json")):
        if not path.stat().st_size and not complete:
            continue
        d = json.loads(path.read_bytes())
        verify_hashes(d, set())
        verify(int(path.stem.split("-")[0]) == d["seed"] and d["environment"] == "Gazebo"
               and len(d["sha256"]) == 11, "trial provenance")
        with TemporaryDirectory() as tmp:
            world = generate(Path(tmp), d["seed"])
            verify(digest(world) == d["world_sha256"] and
                   digest(Path(tmp)/"perseverance/model.sdf") == d["model_sha256"], "profile mismatch")
        if not d["complete"]:
            verify("kill" not in d and not d.get("control") and d.get("output") and
                   all(v == z == 0 for _, v, z in d["output"]), "unscored forward or missing stream")
            incomplete.append(dict(file=path.name, forward=sum(bool(v) for _, v, _ in d.get("output", []))))
            continue
        rows.append(dict(file=path.name, **crash(d)))
    if complete:
        verify([r["seed"] for r in rows] == list(SEEDS), "missing or duplicate seed")
    for mode in ("original", "level", "raised", "substitute", "hidden"):
        data = json.loads((FOLDER/f"perception/{mode}-1.json").read_bytes())
        hashes = data["sha256"].copy()
        if mode != "raised":
            verify(hashes.pop("scripts/perception_v8.py") == digest(FOLDER/"sources/perception_v8.py.txt"),
                   "historical perception source")
        verify_hashes({"sha256": hashes}, set())
        verify(data["mode"] == mode, "wrong experiment")
        verify_profile(data)
        optics[mode] = perception(data)
    if complete:
        operator = json.loads((FOLDER/"operator.json").read_bytes())
        # The recorded Chromium run predates the optional v9 audio control.
        hashes = operator["sha256"].copy()
        verify(digest(ROOT/"reports/v9/sources/page.tsx.txt") == hashes.pop("dashboard/app/page.tsx"),
               "v8 operator page changed")
        verify(digest(ROOT/"reports/v9/sources/validate_operator_v8.py.txt") ==
               hashes.pop("scripts/validate_operator_v8.py"), "v8 operator driver changed")
        verify_hashes({"sha256": hashes}, set())
        check_incidents(operator["events"])
        steps = [e["event"] for e in operator["events"] if not e["event"].startswith("publish")]
        verify(steps == ["operator_required", "operator_required", "stop_requested", "acknowledged",
                         "rearmed", "motion_requested", "decision", "motion_finished",
                         "operator_required", "stop_requested"], "operator sequence")
        verify(all(m["ok"] for m in operator["monitor"]) and
               all(m["speed"] == 0 for m in operator["monitor"][-3:]), "operator publication")
        verify(operator["passed"] and operator["preview_and_witness"] and operator["invalid_status"] == 403
               and operator["drive"] == "completed" and [m["speed"] for m in operator["monitor"] if m["speed"]] == [.04]
               and operator["events"][-1]["event"] == "publish_ok" and operator["events"][-1]["linear"] == 0,
               "live operator integration")
    summary = {}
    for speed in (*SPEEDS, None):
        group = [r for r in rows if speed is None or r["speed"] == speed]
        if group:
            stats = summary[str(speed) if speed else "all"] = dict(n=len(group), late=sum(r["late"] for r in group))
            for key in ("zero_ms", "rest_ms", "travel_mm"):
                values = [r[key] for r in group]
                stats[key] = [min(values), round(median(values), 3), max(values)]
    return dict(summary=summary, incomplete=incomplete, rows=rows, perception=optics)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
