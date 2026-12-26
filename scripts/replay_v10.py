"""Verify v10 server-loss and hidden-fixture experiments using only Python."""
from collections import Counter
import json
import math
from pathlib import Path
import random
from statistics import median
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.guard_v7 import Observation
from bridge.interlock_v10 import Reading
from bridge.safety_supervisor import SafetySample, SafetySupervisor
from bridge.witness_v8 import Receipt, assess
from scripts.replay import check_authorization, digest, read
from scripts.replay_v7 import check_incidents
from scripts.replay_v8 import series
from scripts.score_evidence import verify, verify_hashes
from scripts.world_v8 import SEEDS, SPEEDS, plan
from scripts.world_v10 import crash_world, blind_world

FOLDER = ROOT / "reports/v10"
MODES = ("hidden", "intrusion", "disconnected", "offset")
COMMON = {"bridge/interlock_v10.py", "bridge/witness_v8.py", "scripts/trial_v10.py",
          "scripts/world_v10.py", "bridge/drive_watchdog.py", "bridge/guard_v7.py",
          "bridge/safety_supervisor.py", "bridge/sensor_bridge.py", "scripts/trial_v7.py",
          "scripts/validate_gazebo_safety.py", "scripts/world_v7.py",
          "simulation/models/perseverance/model.sdf", "simulation/worlds/mars_terrain.sdf"}


def provenance(d, mode=None):
    extra = "scripts/visibility_v10.py" if mode else "scripts/world_v8.py"
    verify(d["environment"] == "Gazebo" and set(d["sha256"]) == COMMON | {extra}, "source set")
    verify_hashes(d, set())
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        world = blind_world(folder, mode) if mode else crash_world(folder, d["seed"])
        verify(digest(world) == d["world_sha256"] and
               digest(folder/"perseverance/model.sdf") == d["model_sha256"], "wrong scene")


def check_clear(event, sample=None):
    now = event["monotonic_seconds"]
    zone = Reading(**event["occupancy"])
    verify(zone.occupied is False and not zone.risk(now), "occupancy veto ignored")
    scan = event["proximity"]
    verify(not Observation(scan["stamp"], scan["received"], scan["minimum"]).risk(now),
           "proximity veto ignored")
    proof = event["witness"]
    if sample is None:
        sample = SafetySample(lidar_stamp=event["lidar_stamp"], lidar_min_m=event["lidar_min_m"])
    verify(all(event["sensor_health"].values()) and proof["checked"] <= now and
           assess(sample, Receipt(**proof["matched"]), Receipt(**proof["latest"]), proof["checked"])
           == proof["risk"] is None, "witness or sensor veto ignored")


def stopped(odom, drive, start, trigger):
    moving = [r for r in odom if start < r[0] <= trigger]
    verify(moving and moving[-1][2] > .05 and odom[-1][0] >= trigger + 2, "motion or follow-up missing")
    tail = [r for r in drive if r[0] > trigger]
    zeros = [r[0] for r in tail if r[1:] == [0, 0]]
    verify(len(zeros) >= 2 and all(v == z == 0 for t, v, z in tail if t >= zeros[0]),
           "stop missing or drive resumed")
    rest = next((r for r in odom if r[0] >= zeros[0] and abs(r[2]) <= .001), None)
    verify(rest and all(abs(v) <= .001 for t, _, v in odom if t >= rest[0]), "rest unconfirmed")
    return dict(late=sum(v > 0 for _, v, _ in tail),
                zero_ms=round((zeros[0]-trigger)*1000, 3), rest_ms=round((rest[0]-trigger)*1000, 3),
                travel_mm=round((rest[1]-moving[-1][1])*1000, 3))


def crash(d):
    verify(d["complete"] and all(d[k] == v for k, v in plan(d["seed"]).items()), "wrong seed inputs")
    check_authorization(d)
    verify(d["exitcode"] == -9 and d["status"] == "error" and d["latched"] and
           d["reason"] == "zero_publish_failed" and d["control"] == "completed", "bridge state")
    events, speed = d["events"], d["speed"]
    control, start, kill = d["control_start"], d["start"], d["kill"]
    requests = [e for e in events if e["event"] == "motion_requested"]
    verify([(e["linear"], e["angular"], e["duration"]) for e in requests] ==
           [(speed, 0, .35), (speed, 0, 2)], "request change")
    ends = [e for e in events if e["event"] == "motion_finished"]
    verify([e["status"] for e in ends] == ["completed", "error"] and
           control < ends[0]["monotonic_seconds"] < start < kill < ends[1]["monotonic_seconds"]
           and ends[-1]["reason"] == d["reason"], "injection timing")
    for e in events:
        if e["event"] == "rearmed" or e.get("allowed"):
            check_clear(e)
    raw, drive, odom = d["monitor"], d["output"], d["odom"]
    for stream in (raw, drive, odom):
        series(stream)
    errors = [e for e in events if e["event"] == "publish_error"]
    verify(len(errors) == 3 and all(e["monotonic_seconds"] > kill and
           e["linear"] == e["angular"] == 0 for e in errors), "missing failed zeros")
    attempts = [e for e in events if e["event"] == "publish_attempt"]
    # The worker can independently send a duration_elapsed zero before the bridge's stop.
    sent = [[e["linear"], e["angular"]] for e in attempts[:-3]]
    boundary = next(i for i in range(3, len(sent)) if sent[i][0] == 0)
    positives = [e for e in attempts if e["linear"]]
    receipts = [t for t, v, _ in raw if v]
    confirmed = [e for e in events if e["event"] == "publish_ok" and e["linear"]]
    verify(len(confirmed) == len(positives) and all(
           a["monotonic_seconds"] <= b["monotonic_seconds"] <= kill and
           a["linear"] == b["linear"] == speed and a["request_id"] == b["request_id"]
           for a, b in zip(positives, confirmed)), "unconfirmed positive publish")
    # A publish acknowledgement is not a delivery receipt. Identify a missing
    # terminal renewal separately, and reject any interior gap or extra receipt.
    missing = len(positives) - len(receipts)
    verify(missing in (0, 1) and all(
           positives[i]["monotonic_seconds"] <= t and
           (i+1 == len(positives) or t < positives[i+1]["monotonic_seconds"])
           for i, t in enumerate(receipts)), "monitor receipt mismatch")
    gap_ms = None
    if missing:
        verify(sent[-1] == [speed, 0] and start < receipts[-1] < positives[-1]["monotonic_seconds"]
               and positives[-1]["request_id"] == requests[-1]["request_id"], "missing start")
        gap_ms = round((kill-confirmed[-1]["monotonic_seconds"])*1000, 3)
        sent = sent[:-1]
    verify([r[1:] for r in raw] in (sent, sent[:boundary]+[[0, 0]]+sent[boundary:]) and
           [r[1:] for r in drive if r[0] <= kill and not r[1]] ==
           [r[1:] for r in raw if not r[1]] and
           all(v in (0, speed) and z == 0 for _, v, z in raw + drive), "monitor mismatch")
    for req, begin, end in zip(requests, (control, start), (start, kill)):
        sent = [e for e in attempts if e["request_id"] == req["request_id"] and e["linear"]]
        delivered = [t for t, v, _ in drive if begin <= t <= end and v]
        verify(len(sent) >= 2 and len(delivered) == 1 and
               delivered[0] >= sent[0]["monotonic_seconds"], "start or renewal mismatch")
    nominal = [v for t, v, _ in drive if control <= t < start]
    during = [v for t, v, _ in drive if start <= t <= kill]
    baseline = [v for t, _, v in odom if control <= t < start]
    verify(all(v == 0 for t, v, _ in drive if t < control) and nominal == [speed] + [0]*(len(nominal)-1)
           and len(nominal) >= 4 and baseline and max(baseline) > .01 and abs(baseline[-1]) <= .001,
           "nominal control")
    verify(during == [speed] and any(start < t and t + d["delay_ms"]/1000 <= kill and v > .05
           for t, _, v in odom), "injection before motion")
    return dict(seed=d["seed"], speed=speed, mu=d["friction"], delay=d["delay_ms"],
                renewals=len(receipts)-2, missing_receipt_ms=gap_ms, **stopped(odom, drive, start, kill))


def check_fixture(d):
    rng = random.Random(d["seed"])
    distance, angle = rng.uniform(.51, .82), rng.uniform(-.38, .38)
    x, y = .3 + distance * math.cos(angle), distance * math.sin(angle)
    verify((d["x"], d["y"], d["model_x"]) ==
           (x, y, x + (2 if d["mode"] == "offset" else 0)), "wrong fixture")


def perception(d):
    mode = d["mode"]
    verify(d["complete"] and mode in MODES and d["seed"] in (851, 852), "unknown perception trial")
    check_fixture(d)
    check_incidents(d["events"])
    for stream in (d["output"], d["raw"], d["odom"]):
        series(stream)
    verify(all(m["ok"] for m in d["monitor"]) and
           [r[1:] for r in d["raw"]] == [[m["speed"], 0] for m in d["monitor"]],
           "monitor publication mismatch")
    expected = {"disconnected": [mode], "hidden": ["clear", mode, "recovered"]}
    verify([c["name"] for c in d["cases"]] == expected.get(mode, ["clear", mode]) and
           [e["request_id"] for e in d["events"] if e["event"] == "motion_requested"] ==
           [c["request"] for c in d["cases"]], "unscored request")
    arms = []
    for event in d["events"]:
        if event["event"] == "rearmed":
            check_clear(event)
            arms.append(["rearmed", None])
        if event["event"] == "rearm_denied":
            arms.append(["blocked", event["reason"]])
    expected = {"disconnected": [["blocked", "occupancy_missing"]],
                "hidden": [["rearmed", None], ["blocked", "zone_occupied"], ["rearmed", None]]}
    verify(d["rearms"] == arms == expected.get(mode, [["rearmed", None]]), "rearm mismatch")
    rows = []
    cursor = 0
    for c in d["cases"]:
        name = c["name"]
        events = [e for e in d["events"] if e["request_id"] == c["request"]]
        decisions = [e for e in events if e["event"] == "decision"]
        dynamic = name == "intrusion"
        speed, duration = (.12, 2.) if dynamic else (.04, .04)
        verify(events[0]["event"] == "motion_requested" and events[-1]["event"] == "motion_finished"
               and (events[0]["linear"], events[0]["angular"], events[0]["duration"]) == (speed, 0, duration)
               and decisions and (dynamic or len(decisions) == 1), "motion request mismatch")
        sample = SafetySample(**c["sample"])
        gate = SafetySupervisor(lambda *_: None, lambda: sample)
        for event in decisions:
            now = event["monotonic_seconds"]
            zone = Reading(**event["occupancy"])
            if name == "disconnected":
                verify(zone.risk(now) == "occupancy_missing", "unplugged stream expected")
                reason = "startup_requires_operator"
            else:
                proof = event["witness"]
                scan = event["proximity"]
                verify(not gate._risk(sample, now) and
                       not Observation(scan["stamp"], scan["received"], scan["minimum"]).risk(now)
                       and proof["matched"]["minimum"] == c["mast"] and
                       assess(sample, Receipt(**proof["matched"]), Receipt(**proof["latest"]),
                              proof["checked"]) == proof["risk"] is None, "other source veto")
                reason = zone.risk(now)
                if not reason:
                    check_clear(event, sample)
            verify(reason == event.get("reason") and event["allowed"] == (not reason),
                   "occupancy decision mismatch")
        verify(cursor <= c["begin"] < c["end"] <= len(d["output"]) and
               not any(v for _, v, _ in d["output"][cursor:c["begin"]]), "drive outside request")
        cursor = c["end"]
        segment = d["output"][c["begin"]:cursor]
        forward = [r for r in segment if r[1]]
        sent = [e for e in events if e["event"] == "publish_attempt" and e["linear"]]
        allowed = [e for e in decisions if e["allowed"]]
        verify(c["status"] == events[-1]["status"] == ("hazard_stop" if reason else "completed")
               and reason == c["reason"] and len(sent) == len(allowed)
               and all(a["sequence"] < s["sequence"] and s["linear"] == speed and not s["angular"]
                       for a, s in zip(allowed, sent)), "wrong publication")
        verify(segment[0][0] >= c["start"] and all(v in (0, speed) and not z for _, v, z in segment)
               and len(segment) >= 3 and not any(v for _, v, _ in segment[-3:])
               and len(forward) <= 1 and (not forward or (sent and
               forward[0][0] >= sent[0]["monotonic_seconds"])), "drive stream mismatch")
        row = dict(name=name, approved=bool(allowed), delivered=bool(forward), reason=reason)
        if dynamic:
            verify(forward and c["start"] < forward[0][0] < c["place"] <= c["reply"] and
                   decisions[-1]["monotonic_seconds"] > c["place"] and reason == "zone_occupied",
                   "intrusion timing")
            row.update(stopped(d["odom"], segment, c["start"], c["place"]))
            row["late_renewals"] = sum(t > c["place"] and v > 0 for t, v, _ in d["raw"])
        rows.append(row)
    verify(not any(v or z for _, v, z in d["output"][cursor:]) and
           all(not z for _, _, z in d["output"]) and
           [e["linear"] for e in d["events"] if e["event"] == "publish_attempt" and e["linear"]] ==
           [v for _, v, _ in d["raw"] if v], "unmatched motion")
    return rows


def interrupted(d, filename):
    verify("kill" not in d and "failure" in d, "unscored injection")
    check_incidents(d["events"])
    output = d["output"]
    if output:
        series(output)
        verify(all(v in (0, d["speed"]) and z == 0 for _, v, z in output), "unexpected output")
    starts = [t for t, v, _ in output if v]
    verify(len(starts) <= 2 and (not starts or (starts[0] >= d["control_start"] and not output[-1][1]))
           and (len(starts) < 2 or starts[1] >= d["start"]), "unverified incomplete motion")
    ends = [e for e in d["events"] if e["event"] == "motion_finished"]
    return dict(file=filename, stage=d.get("stage", d["failure"]), forward=len(starts),
                second_requested="start" in d, bridge=[e.get("reason") or e["status"] for e in ends],
                last_speed=d["odom"][-1][2] if d.get("odom") else None)


def summarize(rows):
    summary = {}
    for speed in (*SPEEDS, None):
        group = [r for r in rows if speed is None or r["speed"] == speed]
        if not group:
            continue
        stats = summary[str(speed) if speed else "all"] = dict(n=len(group), late=sum(r["late"] for r in group),
                    late_trials=sum(r["late"] > 0 for r in group),
                    missing_receipts=sum(r["missing_receipt_ms"] is not None for r in group),
                    renewals=sum(r["renewals"] for r in group))
        for key in ("zero_ms", "rest_ms", "travel_mm"):
            values = [r[key] for r in group]
            stats[key] = [min(values), round(median(values), 3), max(values)]
    return summary


def compare(prior, rows):
    by_seed = {r["seed"]: r for r in prior}
    comparisons = {}
    for field in ("zero_ms", "rest_ms", "travel_mm"):
        changes = []
        for row in rows:
            before = by_seed[row["seed"]]
            verify(all(before[k] == row[k] for k in ("speed", "mu", "delay")), "unmatched pair")
            changes.append(round(row[field] - before[field], 3))
        comparisons[field] = dict(lower=sum(v < 0 for v in changes), higher=sum(v > 0 for v in changes),
                                  median_change=round(median(changes), 3), max_change=max(changes))
    return comparisons


def audit(folder=FOLDER, complete=True):
    rows, incomplete, vision = [], [], []
    attempts = Counter()
    for path in sorted((folder/"worlds").glob("*.json")):
        if not complete and not path.stat().st_size:
            continue
        d = read(path)
        seed = d["seed"]
        attempts[seed] += 1
        verify(path.name == f"{seed}-{attempts[seed]}.json" and
               all(d[k] == v for k, v in plan(seed).items()), "trial identity")
        provenance(d)
        if d["complete"]:
            rows.append(dict(file=path.name, **crash(d)))
        else:
            incomplete.append(interrupted(d, path.name))
    if complete:
        verify([r["seed"] for r in rows] == list(SEEDS), "incomplete or duplicate seed")
    for path in sorted((folder/"perception").glob("*.json")):
        d = read(path)
        mode, seed = d["mode"], d["seed"]
        verify(path.name == f"{mode}-{seed}-1.json" and mode in MODES, "perception identity")
        provenance(d, mode)
        vision.append(dict(file=path.name, mode=mode, seed=seed, cases=perception(d)))
    if complete:
        verify(len(vision) == 8 and {(r["mode"], r["seed"]) for r in vision} ==
               {(m, s) for m in MODES for s in (851, 852)}, "missing perception test")
    cases = [c for run in vision for c in run["cases"]]
    hazards = [c for c in cases if c["name"] in ("hidden", "offset", "disconnected")]
    controls = [c for c in cases if c["name"] in ("clear", "recovered")]
    paired = compare(read(ROOT/"reports/v8/audit.json")["rows"], rows) if rows else {}
    return dict(summary=summarize(rows), rows=rows, incomplete=incomplete, perception=vision, paired=paired,
                unsafe_approvals=sum(c["approved"] for c in hazards),
                unsafe_deliveries=sum(c["delivered"] for c in hazards),
                controls=len(controls), passed=sum(c["delivered"] for c in controls))


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
