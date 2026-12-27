"""Recompute the v11 outcomes from command observers and Gazebo physics samples."""
import argparse
import json
import math
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.confirmed_v11 import confirmed, review
from bridge.geometry_v11 import FLOOR, HULLS, REST_SAMPLES, required
from bridge.interlock_v10 import Reading
from bridge.safety_supervisor import SafetySample, SafetySupervisor
from scripts.campaign_v11 import plan
from scripts.replay import digest, read
from scripts.replay_v7 import check_incidents
from scripts.replay_v8 import series
from scripts.replay_v10 import COMMON
from scripts.score_evidence import verify, verify_hashes
from scripts.world_v11 import generate
from scripts import stopping_v11 as fixed

FOLDER = ROOT / "reports/v11"
SOURCES = COMMON | {"scripts/world_v8.py", "scripts/world_v11.py", "scripts/trial_v11.py",
                    "bridge/confirmed_v11.py", "bridge/geometry_v11.py", "bridge/server_v11.py"}
STATIC = {"offset", "hidden", "front", "edge", "visible"}
CONTROL = {"clear", "recovered", "beside"}
BRAKING = {"approach", "intrusion"}
DYNAMIC = BRAKING | {"emergency", "feedback_unplugged", "monitor_loss"}


def source_check(d, expected, driver, first_shutdown=False):
    # The first campaign used process-group teardown. Only the two launchers
    # changed for acknowledged shutdown. Pin each legacy driver to its own file.
    runtime = "scripts/runtime_v11.py"
    sources = set(d["sha256"])
    if runtime in sources:
        verify(sources == expected | {runtime}, "updated sources")
        hashes = dict(d["sha256"])
        if first_shutdown:
            verify(hashes.pop(runtime) == digest(FOLDER/"sources/first-runtime_v11.py.txt"),
                   "shutdown driver mismatch")
        verify_hashes({"sha256": hashes}, set())
    else:
        verify(sources == expected - {runtime}, "legacy sources")
        hashes = dict(d["sha256"])
        archive = FOLDER/"sources"/("original-"+Path(driver).name+".txt")
        verify(hashes.pop(driver) == digest(archive), "original driver mismatch")
        verify_hashes({"sha256": hashes}, set())


def provenance(d, config, first_shutdown=False):
    profile, mode, speed, brake, seed = config
    verify(d["environment"] == "Gazebo", "source set")
    verify(tuple(d[k] for k in ("profile", "mode", "speed", "brake", "seed")) == config,
           "scenario plan mismatch")
    source_check(d, SOURCES, "scripts/trial_v11.py", first_shutdown)
    fault = mode if mode in ("visual_only", "drive_unplugged", "feedback_unplugged") else "none"
    shift = 0. if mode in ("hidden", "visible") else 2.
    verify(d["shift"] == shift, "wrong origin")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        world = generate(folder, profile, brake, fault, shift, mode == "visible")
        verify(digest(world) == d["world_sha256"] and
               digest(folder/"perseverance/model.sdf") == d["model_sha256"], "scene mismatch")


def stationary(r):
    return max(math.hypot(r["vx"], r["vy"]), abs(r["vz"]), *map(abs, r["wheels"])) <= .001


def samples(d):
    rows = d["samples"]
    verify(rows, "missing independent server samples")
    wheels = 6 if d["profile"] == "rover" else 2
    for a, b in zip(rows, rows[1:]):
        verify(a["seq"] < b["seq"] and a["sim"] < b["sim"] and
               a["at"] <= b["at"] <= b["received"] and a["received"] <= b["received"], "feedback clock")
        if "failure" in b:
            verify(b["risk"] == "geometry_unavailable", "missing geometry allowed")
            continue
        verify(len(b["wheels"]) == wheels and all(math.isfinite(b[k]) for k in ("x", "y", "z")),
               "incomplete chassis")
        if a["seq"]+1 == b["seq"] and "x" in a:
            for axis in "xyz":
                v = (b[axis]-a[axis])/(b["sim"]-a["sim"])
                verify(math.isclose(v, b["v"+axis], abs_tol=1e-9), "velocity differs from displacement")
        speed = max(math.hypot(b["vx"], b["vy"]), *map(abs, b["wheels"]), b["target"])
        verify(b["limit"] == required(speed, d["brake"]), "braking limit")
        if b["sim"] >= .8 and abs(b["vz"]) <= .01:
            risk = "braking_boundary" if b["gap"] is not None and b["gap"] <= b["limit"] else None
            verify(risk == b["risk"], "geometry decision")
    return {r["seq"]: r for r in rows}


def match(receipt, index):
    """Arrival times differ between subscribers. All server fields must agree."""
    other = index.get(receipt["seq"])
    verify(other and set(receipt) == set(other)
           and all(other[k] == v for k, v in receipt.items() if k != "received"), "receipt mismatch")


def check_rest(rows, zero):
    post = [r for r in rows if r["at"] >= zero]
    rest = next((i for i, r in enumerate(post) if r["phase"] == "rest"), None)
    verify(rest is not None and rest+1 >= REST_SAMPLES and
           all(stationary(r) for r in post[rest+1-REST_SAMPLES:]), "rest not sustained")
    verify(post[rest]["seq"]-post[rest+1-REST_SAMPLES]["seq"] == REST_SAMPLES-1, "rest gap")
    return post[rest]


def geometry(d, case, measured):
    name = case["name"]
    front, width, _ = HULLS[d["profile"]]
    rng = random.Random(d["seed"])
    radius, angle = rng.uniform(.51, .82), rng.uniform(-.38, .38)
    if name in ("offset", "hidden"):
        verify(d["fixture_x"] == .3+radius*math.cos(angle) and
               d["fixture_y"] == radius*math.sin(angle), "historical position")
    else:
        y = {"edge": width+.20, "beside": width+.30}.get(name, 0.)
        verify(abs(d["fixture_x"]-front-.09-measured["x"]-radius) < .002 and d["fixture_y"] == y,
               "chassis position")
    if name != "beside":
        expected = max(0., d["fixture_x"]-front-.09-measured["x"])
        verify(abs(measured["gap"]-expected) < .002 and expected < FLOOR, "fixture gap")
    else:
        verify(measured["gap"] is None or measured["gap"] > measured["limit"], "side clearance")


def intervention(d, case, rows, output, rest):
    trigger = case["trigger"]
    pre = case["pre"]
    verify(case["begin"] < pre["at"] <= trigger <= case["reply"] < case["end"] and
           pre["phase"] == "running" and min(pre["wheels"]) >= d["speed"]*.92 and
           pre["vx"] >= d["speed"]*.9, "injection before motion")
    verify(output[0][0] <= trigger <= output[1][0] and output[1][0] <= rest["at"], "stop order")
    if case["name"] == "monitor_loss":
        verify(case["exitcode"] == -9 and rest["tripped"], "monitor exit")
    result = dict(zero_ms=round((output[1][0]-trigger)*1000, 3),
                  rest_ms=round((rest["at"]-trigger)*1000, 3),
                  travel_mm=round((rest["x"]-pre["x"])*1000, 3))
    if case["name"] in BRAKING:
        front = HULLS[d["profile"]][0]
        initial = 1.02 if case["name"] == "intrusion" else required(d["speed"], d["brake"])+.012
        verify(case["fixture_x"] == pre["x"]+front+.09+initial and case["fixture_y"] == 0.,
               "wrong placement")
        after = [r for r in rows if r["at"] >= trigger and r["gap"] is not None and r["gap"] < 1.3]
        verify(after and all(abs(case["fixture_x"]-front-.09-r["x"]-r["gap"]) < .002 for r in after),
               "braking geometry")
        veto = next((r for r in after if r["risk"] == "braking_boundary"), None)
        at_boundary = bool(veto and veto["tripped"] and veto["phase"] == "running"
                           and veto["at"] <= output[1][0])
        if not at_boundary:
            # Early interlock stops count as stops, never as successful boundary tests.
            verify(rest["tripped"] or case["reason"] in ("witness_stale", "drive_feedback_stale"),
                   "unexplained intervention")
        minimum = min(r["gap"] for r in after)
        result.update(initial_m=initial, first_m=round(after[0]["gap"], 6), min_m=round(minimum, 6),
                      held=minimum >= FLOOR, boundary=at_boundary)
        if at_boundary:
            result.update(limit_m=round(veto["limit"], 6), veto_m=round(veto["gap"], 6),
                      from_veto_mm=round((rest["x"]-veto["x"])*1000, 3),
                      sim_rest_ms=round((rest["sim"]-veto["sim"])*1000, 3))
    return result


def evaluate(d, case, index):
    name = case["name"]
    begin, end = case["begin"], case["end"]
    events = [e for e in d["events"] if e["request_id"] == case["request"]]
    start, finish = events[0], events[-1]
    duration = 2. if name in DYNAMIC or name == "drive_unplugged" else .45 if name == "visual_only" else .55
    verify(start["event"] == "motion_requested" and finish["event"] == "motion_finished" and
           begin <= start["monotonic_seconds"] <= finish["monotonic_seconds"] <= end and
           start["linear"] == d["speed"] and start["angular"] == 0 and
           start["duration"] == duration == case["seconds"] and
           (case["status"], case["reason"]) == (finish["status"], finish["reason"]), "request outcome")
    decisions = [e for e in events if e["event"] == "decision"]
    attempts = [e for e in events if e["event"] == "publish_attempt"]
    verify(decisions and [e["linear"] for e in attempts[-3:]] == [0]*3 and
           all(e["angular"] == 0 and e["linear"] in (0, d["speed"]) for e in attempts), "stop attempts")
    approved = sum(e["allowed"] for e in decisions)
    verify(approved == sum(bool(e["linear"]) for e in attempts), "authorization count")
    ticket = decisions[0]["ticket"]
    for e in decisions:
        verify(e["ticket"] == ticket and ticket, "request ticket")
        if e["allowed"]:
            row = e["drive"]
            match(row, index)
            verify(row["request"] == ticket and row["target"] == d["speed"]
                   and row["phase"] in ("prepared", "running") and
                   not review(row, e["monotonic_seconds"], d["brake"]) and
                   e["occupancy"]["occupied"] is False and not e["witness"]["risk"] and
                   all(e["sensor_health"].values()), "invalid drive authorization")
    rows = [r for r in d["samples"] if begin <= r["at"] <= end]
    output = [r for r in d["output"] if begin <= r[0] <= end]
    raw = [r for r in d["monitor"] if begin <= r[0] <= end]
    verify(rows and output and output[-1][1] == 0, "missing observation")
    report = dict(name=name, status=case["status"], reason=case["reason"], approved=bool(approved),
                  starts=sum(v > 0 for _, v, _ in output))
    if name in STATIC or name == "beside":
        geometry(d, case, decisions[0]["drive"])
        report["gap"] = round(decisions[0]["drive"]["gap"], 6)
    if name in STATIC or name == "visual_only":
        verify(not approved and not report["starts"] and not any(v for _, v, _ in raw)
               and case["latched"] and case["status"] == "hazard_stop", "unsafe approval")
        if name == "visual_only":
            verify(all(r["risk"] == "geometry_unavailable" for r in rows), "silent missing geometry")
        else:
            verify(all(stationary(r) for r in rows), "motion under veto")
            if name in ("offset", "front", "edge"):
                e = decisions[0]
                sample = SafetySample(**case["sample"])
                baseline = SafetySupervisor(lambda *_: None, lambda: sample)
                verify(not baseline._risk(sample, e["monotonic_seconds"]) and
                       not Reading(**e["occupancy"]).risk(e["monotonic_seconds"]) and
                       not e["witness"]["risk"] and e["proximity"]["minimum"] >= FLOOR and
                       case["reason"] == e["drive"]["risk"] == "braking_boundary", "wrong veto")
                match(e["drive"], index)
        return report

    verify(approved and raw and raw[0][1] == d["speed"] and report["starts"] == 1 and
           output[0][1] == d["speed"] and len(output) >= 2 and
           all(v == 0 for _, v, _ in output[1:]), "missing or repeated drive start")
    owned = [r for r in rows if r.get("request") == ticket]
    verify(owned and owned[-1]["zero"] is not None and
           begin <= owned[-1]["started"] <= output[0][0] and
           owned[-1]["zero"] <= output[1][0], "start and zero times")
    rest = check_rest(owned, owned[-1]["zero"])
    moving = [r for r in owned if r["phase"] == "running" and min(r["wheels"]) > .002 and r["vx"] > .002]
    report.update(peak_mps=round(max(r["vx"] for r in owned), 5),
                  displacement_mm=round((rest["x"]-rows[0]["x"])*1000, 3))
    if name == "drive_unplugged":
        verify(not moving and all(stationary(r) for r in owned) and rest["moved"] is None
               and case["latched"] and case["reason"] == "drive_start_unconfirmed" and
               case["status"] == "hazard_stop", "false completion on disconnected drive")
        return report
    verify(moving and report["displacement_mm"] > 0 and rest["moved"] is not None, "missing motion")
    if name in CONTROL:
        if case["status"] != "completed":
            verify(case["latched"] and case["reason"] == "server_trip" and rest["tripped"]
                   and not any(e["event"] == "awaiting_drive" for e in events), "unexplained control failure")
            report["control_failed"] = True
            return report
        verify(case["status"] == "completed" and not case["latched"] and
               ticket == finish["ticket"] == case["ticket"] and
               sum(e["event"] == "awaiting_drive" for e in events) == 1 and
               confirmed(finish["drive"], ticket, begin, finish["monotonic_seconds"], d["brake"]) and
               finish["drive"]["seq"] >= rest["seq"] and output[1][0] < finish["monotonic_seconds"],
               "unconfirmed completion")
        match(finish["drive"], index)
    else:
        verify(case["latched"] and case["status"] in ("error", "hazard_stop"), "unsafe completion")
        if name == "feedback_unplugged":
            verify(case["reason"] == "drive_feedback_stale", "feedback loss undetected")
        if name == "emergency":
            verify(any(e["event"] == "stop_requested" and e["monotonic_seconds"] >= case["trigger"]
                       for e in d["events"]), "missing emergency")
        match(case["pre"], index)
        report.update(intervention(d, case, rows, output, rest))
    return report


def trial(d):
    verify(d["complete"], "incomplete attempt")
    check_incidents(d["events"])
    mode = d["mode"]
    arms = [["rearmed", None]]
    names = [mode]
    if mode in STATIC:
        names = ["clear", mode, "recovered"]
        verify(len(d["arms"]) == 3 and d["arms"][1][0] == "blocked", "rearm under obstruction")
        arms += [d["arms"][1], ["rearmed", None]]
    if mode == "beside":
        names = ["clear", mode]
    if mode == "visual_only":
        arms = [["blocked", "geometry_unavailable"]]
    verify(d["arms"] == arms == [["rearmed" if e["event"] == "rearmed" else "blocked", e.get("reason")]
           for e in d["events"] if e["event"] in ("rearmed", "rearm_denied")], "rearm record")
    cases = d["cases"]
    verify([c["name"] for c in cases] == names and all(a["end"] < b["begin"] for a, b in zip(cases, cases[1:])),
           "case order")
    for kind in ("motion_requested", "motion_finished"):
        verify([e["request_id"] for e in d["events"] if e["event"] == kind] == [c["request"] for c in cases],
               "unmatched request")
    for key in ("output", "monitor", "odom"):
        series(d[key])
    for stream in (d["output"], d["monitor"]):
        verify(all(w == 0 and (not v or (v == d["speed"] and
                   any(c["begin"] <= at <= c["end"] for c in cases))) for at, v, w in stream),
               "unscored movement")
    index = samples(d)
    return [evaluate(d, case, index) for case in cases]


def inspect_partial(d, filename):
    """Keep aborted trials visible, including any motion before abort."""
    verify(d.get("failure") and not d["complete"], "unlabelled partial")
    events = d.get("events", [])
    check_incidents(events)
    output = d.get("output", [])
    series(output)
    return dict(file=filename, failure=d["failure"], starts=sum(v > 0 for _, v, _ in output),
                statuses=[c.get("status", "unfinished") for c in d["cases"]],
                last_zero=bool(output and output[-1][1:] == [0., 0.]))


def audit(folder=FOLDER/"worlds"):
    configs = dict(plan())
    rows, partial = {}, []
    for file in sorted(folder.glob("*.json")):
        key, suffix = file.stem.rsplit("-", 1)
        verify(key in configs and suffix.isdigit(), "unknown record")
        d = read(file)
        provenance(d, configs[key])
        if not d["complete"]:
            partial.append(inspect_partial(d, file.name))
            continue
        verify(key not in rows, "duplicate completion")
        rows[key] = dict(file=file.name, profile=d["profile"], mode=d["mode"], speed=d["speed"],
                         brake=d["brake"], seed=d["seed"], cases=trial(d))
    verify(set(rows) == set(configs), "missing trials")
    cases = [c for r in rows.values() for c in r["cases"]]
    return dict(rows=list(rows.values()), incomplete=partial,
                controls=sum(c["name"] in CONTROL for c in cases),
                completed=sum(c["name"] in CONTROL and c["status"] == "completed" for c in cases),
                hazards=sum(c["name"] in STATIC for c in cases),
                shortfalls=[r["file"] for r in rows.values() if r["cases"][0].get("held") is False])


def pilots():
    results = []
    for path in sorted((FOLDER/"pilots").glob("*.json")):
        d = read(path)
        verify(set(d["sha256"]) == SOURCES, "pilot source set")
        for name, expected in d["sha256"].items():
            source = ROOT/name
            if name.endswith("_v11.py"):
                source = FOLDER/"sources"/f"{path.name[0]}-{source.name}.txt"
            verify(digest(source) == expected, "unresolved pilot source")
        gaps = [r["gap"] for r in d.get("samples", []) if r.get("gap") is not None]
        results.append(dict(file=path.name, complete=d["complete"],
                            minimum_m=round(min(gaps), 6) if gaps else None,
                            outcomes=[c.get("status", "unfinished") for c in d["cases"]]))
    verify(len(results) == 13, "missing development runs")
    return results


def fixed_trial(d):
    verify(d["complete"], "missing run")
    return fixed_measurements(d)


def fixed_measurements(d):
    """Inspect a closed measurement stream. Lifecycle success is checked separately."""
    check_incidents(d["events"])
    index = samples(d)
    reserve = d["mode"] == "reserve"
    verify([c["name"] for c in d["cases"]] == (["fast", "fixed"] if reserve else ["fixed"]),
           "fixed sequence")
    attempts = [e for e in d["events"] if e["event"] == "motion_requested"]
    verify([e["request_id"] for e in attempts] == [c["request"] for c in d["cases"]]
           and [e["linear"] for e in attempts] == ([.15, .03] if reserve else [d["speed"]])
           and all(e["angular"] == 0 and e["duration"] == 2. for e in attempts), "fixed request")
    if reserve:
        fast = d["cases"][0]
        events = [e for e in d["events"] if e["request_id"] == fast["request"]]
        deny, = [e for e in events if e["event"] == "decision"]
        verify(fast["status"] == "hazard_stop" and fast["latched"] and not deny["allowed"]
               and deny["reason"] == fast["reason"] == "braking_boundary"
               and not any(e["linear"] for e in events if e["event"] == "publish_attempt")
               and required(.03, d["brake"]) < deny["drive"]["gap"] < required(.15, d["brake"]),
               "speed veto")
        match(deny["drive"], index)
    case = d["cases"][-1]
    events = [e for e in d["events"] if e["request_id"] == case["request"]]
    verify(case["latched"] and case["status"] == events[-1]["status"] == "hazard_stop"
           and events[-1]["event"] == "motion_finished" and events[-1]["reason"] == case["reason"],
           "unlocked braking result")
    permits = [e for e in events if e["event"] == "decision" and e["allowed"]]
    verify(permits and len(permits) == sum(e["event"] == "publish_attempt" and e["linear"] > 0
                                          for e in events), "fixed permissions")
    ticket = permits[0]["ticket"]
    for e in permits:
        r = e["drive"]
        match(r, index)
        verify(ticket and r["request"] == ticket == e["ticket"] and r["target"] == d["speed"]
               and not review(r, e["monotonic_seconds"], d["brake"]), "invalid fixed permit")
    for key in ("monitor", "output", "odom"):
        series(d[key])
    forward, = [t for t, v, w in d["output"] if v]
    verify(case["begin"] <= forward < case["end"] and
           all(w == 0 and (not v or v == d["speed"] and case["begin"] <= t <= case["end"])
               for stream in (d["monitor"], d["output"]) for t, v, w in stream), "fixed commands")
    zero = next(t for t, v, _ in d["output"] if t > forward and v == 0)
    rows = [r for r in d["samples"] if r.get("request") == ticket]
    verify(rows and all(r["gap"] is not None and abs(r["gap"]+r["x"]-d["initial"]) < .002 for r in rows),
           "fixed geometry")
    stop = rows[-1]["zero"]
    rest = check_rest(rows, stop)
    verify(rows[-1]["moved"] and stop <= zero <= rest["at"] and
           any(r["vx"] > .002 and min(r["wheels"]) > .002 for r in rows), "fixed movement")
    veto = next((r for r in rows if r["risk"] == "braking_boundary" and r["phase"] == "running"
                 and r["tripped"] and r["at"] <= zero), None)
    gap = min(r["gap"] for r in rows)
    result = dict(boundary=bool(veto), held=gap >= FLOOR, min_m=round(gap, 6),
                  peak_mps=round(max(r["vx"] for r in rows), 5), reason=case["reason"])
    if veto:
        result.update(limit_m=round(veto["limit"], 6), veto_m=round(veto["gap"], 6),
                      from_veto_mm=round((rest["x"]-veto["x"])*1000, 3),
                      sim_rest_ms=round((rest["sim"]-veto["sim"])*1000, 3))
    return result


def fixed_provenance(d, key, suffix, configs, first_shutdown=False):
    verify(key in configs and suffix.isdigit() and d["environment"] == "Gazebo"
           and all(d[k] == v for k, v in configs[key].items()), "fixed inputs")
    source_check(d, set(fixed.SOURCES), "scripts/stopping_v11.py", first_shutdown)
    with TemporaryDirectory() as tmp:
        w = fixed.world(Path(tmp), d)
        verify(digest(w) == d["world_sha256"] and digest(Path(tmp)/"perseverance/model.sdf")
               == d["model_sha256"], "fixed scene")


def audit_fixed(folder=FOLDER/"fixed"):
    configs, rows, partial = dict(fixed.conditions()), {}, []
    for path in sorted(folder.glob("*.json")):
        key, suffix = path.stem.rsplit("-", 1)
        d = read(path)
        fixed_provenance(d, key, suffix, configs)
        if not d["complete"]:
            partial.append(inspect_partial(d, path.name))
            continue
        verify(key not in rows, "duplicate fixed completion")
        rows[key] = dict(file=path.name, **configs[key], **fixed_trial(d))
    verify(set(rows) == set(configs), "missing fixed trials")
    return dict(rows=list(rows.values()), incomplete=partial)


def followups():
    """Independent reruns are never used to replace a primary outcome."""
    summary = []
    for sub in ("rechecks", "teardown"):
        for p in sorted((FOLDER/sub).glob("*.json")):
            key, suffix = p.stem.rsplit("-", 1)
            d = read(p)
            first = sub == "rechecks"
            if d["mode"] == "fixed":
                fixed_provenance(d, key, suffix, dict(fixed.conditions()), first)
            else:
                provenance(d, dict(plan())[key], first)
            name = f"{sub}/{p.name}"
            if not d["complete"]:
                summary.append(dict(complete=False, **inspect_partial(d, name)))
            elif d["mode"] == "fixed":
                summary.append(dict(complete=True, file=name, result=fixed_trial(d)))
            else:
                summary.append(dict(complete=True, file=name, cases=trial(d)))
    verify(len(summary) == 9, "missing follow-up attempts")
    return summary


def results(folder=FOLDER):
    return dict(campaign=audit(folder/"worlds"), fixed=audit_fixed(folder/"fixed"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=FOLDER)
    print(json.dumps(results(parser.parse_args().folder), indent=2, allow_nan=False))
