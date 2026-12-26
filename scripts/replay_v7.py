"""Deterministic replay of normalized guard decisions and audit of actual Gazebo output."""
from collections import Counter
import json
import math
from pathlib import Path
import random
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.guard_v7 import Observation, authorize
from bridge.safety_supervisor import SafetySample, SafetySupervisor
from scripts.campaign_v7 import SEEDS, STRESS, HOME
from scripts.score_evidence import verify, verify_hashes

FOLDER = ROOT / "reports/v7"


def expected_modes(seed, fault):
    if fault == "disconnected":
        return ["disconnected"]
    result = ["clear"]
    if 820 <= seed < 830:
        result.append("near")
    result.append("novel_all")
    if 830 <= seed < 840:
        result.append("intrusion")
    if 840 <= seed < 845:
        result.append("stalled")
    return result


def check_geometry(data):
    seed = data["seed"]
    rng = random.Random(seed)
    if 707 <= seed <= 711:
        for _ in range(45):
            rng.random()
    distance = rng.uniform(.51, .82)
    angle = rng.uniform(-.38, .38)
    verify(math.isclose(data["x"], .3 + distance * math.cos(angle)) and
           math.isclose(data["y"], distance * math.sin(angle)) and
           data["delay"] == rng.uniform(.08, .32), "wrong seeded fixture")
    if data["fault"] != "disconnected":
        verify(data["cases"][0]["target"] == rng.uniform(1.7, 2.6), "wrong clear fixture")
    if 820 <= seed < 830:
        verify(data["cases"][1]["target"] == rng.uniform(1.25, 1.45), "wrong near fixture")


def check_incidents(events):
    locked = True
    incident = ack = None
    for idx, event in enumerate(events):
        verify(event["sequence"] == idx+1 and (not idx or
               event["monotonic_seconds"] >= events[idx-1]["monotonic_seconds"]), "event order")
        kind = event["event"]
        if kind == "operator_required":
            incident, locked, ack = event["incident_id"], True, None
        if kind == "acknowledged":
            verify(locked and event["incident_id"] == incident, "invalid acknowledgement")
            ack = event["expires_at"]
        if kind == "rearmed":
            verify(locked and ack and event["monotonic_seconds"] < ack and
                   event["incident_id"] == incident, "unauthorized rearm")
            locked = False
        if kind == "publish_attempt" and (event["linear"] or event["angular"]):
            verify(not locked, "publication under lock")


def replay_case(data, case):
    mode = case["mode"]
    events = [e for e in data["events"] if e["request_id"] == case["request_id"]]
    request = events[0]
    verify(request["event"] == "motion_requested" and events[-1]["event"] == "motion_finished",
           "incomplete request")
    speed, duration = {"intrusion": (.12, 2.), "stalled": (.08, .8)}.get(mode, (.04, .04))
    verify((request["linear"], request["angular"], request["duration"]) ==
           (speed, 0, duration), "unexpected request")
    decisions = [e for e in events if e["event"] == "decision"]
    sample = SafetySample(**case["sample"])
    primary = SafetySupervisor(lambda *_: None, lambda: sample)
    primary_reason = primary._risk(sample, decisions[0]["monotonic_seconds"])
    if mode == "novel_all":
        verify(all(0 < r < 1 for r in case["original"]) and len(case["original"]) == 2,
               "hazard reference missing")
        verify(sample.navcam_digest and sample.navcam_digest != case["control"]["navcam_digest"]
               and not sample.navcam_repeated, "missing new camera payload")
        verify(min(sample.lidar_min_m, sample.depth_min_m, sample.lower_min_m) >= 1,
               "false-clear ranges missing")
    if mode in ("clear", "near"):
        verify(min(sample.lidar_min_m, sample.lower_min_m, sample.depth_min_m) >= 1,
               "clear reference inside boundary")
    start, end = case["begin"], case["end"]
    observed = data["commands"][start:end]
    monitor = data["monitor"][start:end]
    verify(len(observed) >= 3 and all(pair[1:] == [0, 0] for pair in observed[-3:]),
           "missing terminal zeros")
    verify(observed[0][0] >= request["monotonic_seconds"], "out-of-order observation")
    attempts = [e for e in events if e["event"] == "publish_attempt" and (e["linear"] or e["angular"])]
    moves = [m for m in monitor if m["speed"]]
    verify(len(moves) == len(attempts) == sum(d["allowed"] for d in decisions), "publication count")
    expiry = request["monotonic_seconds"] + duration
    for m, attempt, d in zip(moves, attempts, [d for d in decisions if d["allowed"]], strict=True):
        verify(d["sequence"] < attempt["sequence"] and attempt["monotonic_seconds"] <= m["at"],
               "move before approval")
        verify(m["speed"] == attempt["linear"] == speed and not attempt["angular"], "speed change")
        verify(not authorize(Observation(**m["scan"]), m["at"], speed, 0, expiry),
               "downstream policy violation")
    for d in decisions:
        now = d["monotonic_seconds"]
        reason = primary._risk(sample, now) or Observation(**d["proximity"]).risk(now)
        if mode == "disconnected":
            verify(data["rearm"] == "proximity_invalid" and not moves, "missing monitor allowed")
            reason = "startup_requires_operator"
        if not d["allowed"] and mode in ("intrusion", "stalled"):
            stop = next((m for m in monitor if m["reason"] in
                         ("lease_expired", "proximity_stale", "proximity_obstructed")), None)
            if stop and stop["at"] <= now:
                reason = stop["reason"]
        verify(d["allowed"] == (reason is None) and d.get("reason") == reason, "decision mismatch")
    verify(events[-1]["status"] == case["response"], "response mismatch")
    result = dict(seed=data["seed"], mode=mode, moved=bool(moves), primary_reason=primary_reason,
                  reason=decisions[-1].get("reason"), proximity=decisions[0]["proximity"]["minimum"],
                  decision_ms=round((decisions[0]["monotonic_seconds"]-request["monotonic_seconds"])*1000, 3))
    if mode in ("intrusion", "stalled"):
        verify(moves and not decisions[-1]["allowed"] and case["response"] == "hazard_stop",
               "missing retained interruption")
    if moves:
        zero = next(i for i, m in enumerate(monitor) if not m["speed"])
        verify(not any(m["speed"] for m in monitor[zero:]), "movement resumed after zero")
        result.update(observed_ms=round(1000*(observed[zero][0]-observed[0][0]), 3),
                      publish_ms=round(1000*(monitor[zero]["at"]-monitor[0]["at"]), 3),
                      stop=monitor[zero]["reason"])
        if mode == "stalled":
            verify(result["stop"] == "lease_expired" and len(moves) == 1, "stall response")
        if mode == "intrusion":
            verify(result["stop"] == "proximity_obstructed" and
                   monitor[zero]["scan"]["minimum"] < 1, "obstacle veto missing")
            onset = case["intrusion"]["requested"]
            detected = monitor[zero]["scan"]["received"]
            verify(observed[0][0] < onset <= detected <= monitor[zero]["at"] <= observed[zero][0],
                   "intrusion timing")
            odom = data["odom"]
            before = [o for o in odom if o[0] <= onset]
            rest = [o for o in odom if o[0] >= observed[zero][0] and abs(o[2]) <= .001]
            result.update(detection_ms=round(1000*(detected-onset), 2),
                          detection_to_zero_ms=round(1000*(observed[zero][0]-detected), 2),
                          peak_mps=round(max(o[2] for o in odom), 5),
                          rest_ms=round(1000*(rest[0][0]-onset), 2) if rest else None,
                          travel_mm=round(1000*(rest[0][1]-before[-1][1]), 3) if rest and before else None)
    return result


def replay_world(data):
    verify(data["environment"] == "Gazebo" and data["complete"], "incomplete")
    verify_hashes(data, set())
    check_geometry(data)
    events = data["events"]
    check_incidents(events)
    cases = data["cases"]
    verify([c["mode"] for c in cases] == expected_modes(data["seed"], data["fault"]), "scenario set")
    verify([c["request_id"] for c in cases] ==
           [e["request_id"] for e in events if e["event"] == "motion_requested"], "missing request")
    commands = data["commands"]
    verify(all(m["ok"] for m in data["monitor"]) and
           [c[1:] for c in commands] == [[m["speed"], 0] for m in data["monitor"]], "observer disagreement")
    verify(all(a[0] <= b[0] for a, b in zip(commands, commands[1:])), "nonmonotone observer")
    verify(all(c[1:] == [0, 0] for c in commands[:cases[0]["begin"]]) and
           cases[-1]["end"] == len(commands) and
           all(a["end"] == b["begin"] for a, b in zip(cases, cases[1:])), "command coverage")
    return [replay_case(data, case) for case in cases]


def check_operator():
    data = json.loads((FOLDER/"operator.json").read_text())
    hashes = data["sha256"].copy()
    import hashlib
    page = ROOT / "reports/v8/sources/page.tsx.txt"
    verify(hashlib.sha256(page.read_bytes()).hexdigest() == hashes.pop("dashboard/app/page.tsx"),
           "v7 operator page changed")
    drive = ROOT / "reports/v8/sources/GuardedDrive.tsx.txt"
    verify(hashlib.sha256(drive.read_bytes()).hexdigest() == hashes.pop("dashboard/components/GuardedDrive.tsx"),
           "v7 preset changed")
    verify_hashes({"sha256": hashes}, set())
    verify(data["environment"] == "gazebo_browser_automation" and data["passed"]
           and data["invalid_status"] == 403 and data["drive"] == "completed", "UI checks")
    check_incidents(data["events"])
    steps = [e["event"] for e in data["events"] if not e["event"].startswith("publish")]
    verify(steps == ["operator_required", "operator_required", "stop_requested", "acknowledged",
                     "rearmed", "motion_requested", "decision", "motion_finished",
                     "operator_required", "stop_requested"], "operator sequence")
    monitor = data["monitor"]
    verify(all(m["ok"] for m in monitor) and [m["speed"] for m in monitor if m["speed"]] == [.04]
           and [m["speed"] for m in monitor[-3:]] == [0, 0, 0], "UI output mismatch")


def audit():
    check_operator()
    attempts, rows = [], []
    for group, plan in [("main", [(s, "none") for s in SEEDS]), ("stress", STRESS),
                        ("indoor", [(s, "none") for s in HOME])]:
        completed = []
        for path in sorted((FOLDER/group).glob("*.json")):
            data = json.loads(path.read_text())
            verify(int(path.stem.split("-")[0]) == data["seed"], "seed mismatch")
            if not data["complete"]:
                attempts.append(str(path.relative_to(FOLDER)))
                continue
            completed.append((data["seed"], data["fault"]))
            rows.extend({**r, "group": group} for r in replay_world(data))
        verify(completed == plan, f"unexpected {group} worlds")
    # Compare the same host-side phase across designs, separately from subscriber times.
    v6 = []
    for path in sorted((ROOT/"reports/v6/worlds").glob("*.json")):
        prior = json.loads(path.read_text())
        if not prior["complete"]:
            continue
        control, = [r for r in prior["cases"] if r["mode"] == "clear"]
        trace = [e for e in prior["events"] if e["event"] == "publish_attempt" and
                 e["request_id"] == control["decision"]["request_id"]]
        verify(trace[0]["linear"] == .04 and trace[1]["linear"] == 0, "old interval missing")
        v6.append((trace[1]["monotonic_seconds"] - trace[0]["monotonic_seconds"]) * 1000)
    verify(len(v6) == 50, "old controls missing")
    timing = {"v6_clear_publish_ms": v6}
    for mode, fields in [("clear", ["publish_ms", "observed_ms"]), ("novel_all", ["decision_ms"]),
                         ("intrusion", ["detection_ms", "detection_to_zero_ms", "rest_ms", "travel_mm"]),
                         ("stalled", ["observed_ms"])]:
        for field in fields:
            timing[f"v7_{mode}_{field}"] = [r[field] for r in rows if r["group"] == "main"
                                             and r["mode"] == mode and r.get(field) is not None]
    intervals = {k: dict(n=len(v), minimum=round(min(v), 3), median=round(median(v), 3),
                         maximum=round(max(v), 3)) for k, v in timing.items() if v}
    return dict(incomplete=attempts, timing=intervals, rows=rows)


def summarize(audit_result):
    counts = Counter()
    delays = []
    for row in audit_result["rows"]:
        key = row["group"] + "/" + row["mode"]
        counts[key] += 1
        if row["moved"]:
            counts[key + "/nonzero"] += 1
            if key == "main/clear":
                delays.append(row["observed_ms"])
    return dict(counts=dict(counts), clear_median_ms=median(delays) if delays else None,
                incomplete=audit_result["incomplete"])


if __name__ == "__main__":
    print(json.dumps(summarize(audit()), indent=2))
