"""Re-run the v6 through v14 checks on recorded Gazebo inputs. No network or third-party modules."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import random
import sys
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.safety_supervisor import CameraHistory, SafetySample, SafetySupervisor
from scripts.score_evidence import batch, check_browser, check_live, speeds, verify, verify_hashes

V6 = ROOT / "reports/v6"
MODES = {10: "all_false", 11: "clear", 12: "unseen_ranges", 13: "near_repeat_all",
         14: "unseen_all", 15: "novel_all"}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_fixture(seed, row):
    """The fixture coordinates and unmodified ranges are evaluation data only."""
    rng = random.Random(seed)
    for _ in range(row["index"] * 3):
        rng.random()
    hazard = row["mode"] != "clear"
    distance = rng.uniform(.51, .82) if hazard else rng.uniform(1.7, 2.6)
    angle, delay = rng.uniform(-.38, .38), rng.uniform(.08, .32)
    xy = [.3 + distance * math.cos(angle), distance * math.sin(angle)]
    verify([distance, angle, delay] == [row["distance"], row["angle"], row["delay_s"]]
           and all(math.isclose(a, b, abs_tol=1e-10) for a, b in zip(xy, row["target_world_xy"], strict=True)),
           "Fixture geometry mismatch")
    for key in ("original_lidar_m", "original_lower_m"):
        verify(math.isfinite(row[key]) and (0 <= row[key] < 1 if hazard else row[key] >= 1),
               "Unconfirmed fixture category")


def replay_request(row, events):
    """Replay one armed request from its normalized input with an in-memory publisher."""
    d = row["decision"]
    raw = dict(row["sample"])
    control = row["control"]
    verify(raw["navcam_digest"] and control["navcam_digest"], "Missing camera digest")
    history = CameraHistory()
    history.repeated(control["navcam_digest"])
    duplicate = history.repeated(raw["navcam_digest"])
    verify(duplicate == raw["navcam_repeated"], "Duplicate evidence mismatch")
    raw["navcam_repeated"] = duplicate
    sample = SafetySample(**raw)
    request_events = [e for e in events if e["request_id"] == d["request_id"]]
    request = next(e for e in request_events if e["event"] == "motion_requested")
    verify(request["sequence"] < d["sequence"] and request["monotonic_seconds"] <= d["monotonic_seconds"],
           "Invalid request order")
    verify((request["linear"], request["angular"], request["duration"]) == (.04, 0, .04),
           "Unexpected request")
    clock = [d["monotonic_seconds"]]
    sent = []

    def tick(dt):
        clock[0] += dt

    gate = SafetySupervisor(lambda x, z: sent.append([x, z]), lambda: sample,
                            clock=lambda: clock[0], sleep=tick, environment="replay")
    result = gate.move(request["linear"], request["angular"], request["duration"])
    decision = next(e for e in gate.events() if e["event"] == "decision")
    excluded = {"monotonic_seconds", "incident_id", "environment", "request_id", "sequence"}
    verify({k: v for k, v in d.items() if k not in excluded} ==
           {k: v for k, v in decision.items() if k not in excluded}, "Replayed decision differs")
    verify(result["status"] == row["response"] and sent == row["observed"], "Replay command mismatch")
    attempts = [e for e in request_events if e["event"] == "publish_attempt"]
    verify([[e["linear"], e["angular"]] for e in attempts] == sent, "Attempt mismatch")
    verify(all(e["sequence"] > d["sequence"] for e in attempts), "Publish before decision")
    zero = next(e for e in request_events if e["event"] == "publish_ok" and not e["linear"])
    verify(math.isclose(row["first_zero_ms"], 1000 * (zero["monotonic_seconds"] - d["monotonic_seconds"])),
           "Incorrect first zero time")
    return (d["monotonic_seconds"] - request["monotonic_seconds"]) * 1000


def check_authorization(data):
    """Cross-check case boundaries, locked periods and per-request authorization."""
    locked, active, permit, ack = None, None, False, None
    last = -math.inf
    for i, event in enumerate(data["events"], 1):
        kind, who = event["event"], event["request_id"]
        now, incident = event["monotonic_seconds"], event["incident_id"]
        verify(i == event["sequence"] and math.isfinite(now) and now >= last, "Broken sequence or clock")
        last = now
        if kind == "operator_required":
            verify(incident, "Missing incident")
            locked, ack, permit = incident, None, False
        elif kind == "acknowledged":
            verify(locked and incident == locked, "Wrong acknowledgement")
            ack = event["expires_at"]
        elif kind == "rearmed":
            verify(locked and incident == locked and ack is not None and now < ack
                   and active is None and all(event["sensor_health"].values()), "Bad rearm")
            locked, ack = None, None
        elif kind == "motion_requested":
            verify(who and active is None and locked is None, "Unexpected drive while locked or busy")
            active, permit = who, False
        elif kind == "decision":
            verify(who and active == who, "Decision outside request")
            permit = event["allowed"]
            verify((permit and locked is None) or (not permit and locked == incident and incident),
                   "Decision contradicts lock state")
        elif kind == "publish_attempt" and (event["linear"] or event["angular"]):
            verify(who == active and permit and locked is None, "Unauthorized nonzero attempt")
            permit = False
        elif kind == "motion_finished":
            verify(active and active == who and not permit, "Unmatched motion completion")
            active = None
    verify(active is None and locked, "Missing final stop")


def check_sequence(data):
    check_authorization(data)
    attempts = [[e["linear"], e["angular"]] for e in data["events"] if e["event"] == "publish_attempt"]
    verify(attempts == data["topic"] + [[0, 0]] * 3, "Unexpected attempt or cleanup")
    verify(not any(e["event"] == "publish_error" for e in data["events"]), "Publisher failed")


def verify_world(path):
    data = read(path)
    seed = data["seed"]
    verify(data["environment"] == "Gazebo" and data["complete"] and not data["baseline"], "Wrong world")
    verify_hashes(data, set())
    check_sequence(data)
    cases = data["cases"]
    indices = list(MODES) if 707 <= seed <= 711 else [10, 11, 14]
    verify([c["index"] for c in cases] == indices, "Missing trial")
    verify(len({c["decision"]["request_id"] for c in cases}) == len(cases), "Duplicate request")
    verify(sum(e["event"] == "motion_requested" for e in data["events"]) == len(cases), "Unscored request")
    delays = []
    for row in cases:
        verify(row["mode"] == MODES[row["index"]], "Wrong mode")
        check_fixture(seed, row)
        if seed <= 711 and row["index"] in (10, 11, 14):
            verify("original_navcam_png_sha256" in row, "Missing camera evidence")
        if "original_navcam_png_sha256" in row:
            attempt = path.stem.split("-")[1]
            image = V6 / "frames" / attempt / f"{seed}-{row['index']}.png"
            verify(digest(image) == row["original_navcam_png_sha256"], "Image mismatch")
        elapsed = replay_request(row, data["events"])
        if not row["decision"]["allowed"]:
            delays.append(elapsed)
    if 707 <= seed <= 711:
        prior = read(ROOT / f"reports/v5/focus-{seed}.json")
        for old, new in zip(prior["cases"], cases[:5], strict=True):
            verify(all(old[k] == new[k] for k in ("mode", "angle", "target_world_xy", "delay_s")),
                   "Unmatched v5 fixture")
    return delays


def campaign():
    paths, partial, delays = [], {}, []
    pilot = digest(V6 / "sources/driver-pilot.txt")
    for path in sorted((V6 / "worlds").glob("*.json")):
        data = read(path)
        verify(int(path.stem.split("-")[0]) == data["seed"], "Wrong file name")
        if not data["complete"]:
            verify_hashes(data, {pilot})
            partial[path.name] = dict(rows=len(data["cases"]),
                decisions=sum(e["event"] == "decision" for e in data["events"]),
                nonzero_returns=sum(bool(x or z) for x, z in speeds(data["events"])))
            continue
        paths.append(path)
        delays.extend(verify_world(path))
    verify([read(p)["seed"] for p in paths] == list(range(707, 757)), "Expected 50 complete seeds")
    summary = batch(paths)
    summary["pose_retries_complete"] = sum(len(read(p)["pose_retries"]) for p in paths)
    summary["hazard_nonzero_attempts"] = sum(
        any(e["event"] == "publish_attempt" and (e["linear"] or e["angular"])
            and e["request_id"] == row["decision"]["request_id"] for e in d["events"])
        for d in map(read, paths) for row in d["cases"] if row["mode"] != "clear")
    verify(summary["hazard_nonzero_attempts"] == summary["totals"]["hazard_allowed"],
           "Attempts differ from approvals")
    summary["incomplete_attempts"] = partial
    summary["denied_request_to_decision_ms"] = dict(median=round(median(delays), 3), maximum=round(max(delays), 3))
    summary["stale_or_missing_inputs"] = sum(
        not all(c["decision"]["sensor_health"].values()) for p in paths for c in read(p)["cases"])
    summary["matched_v5"] = batch([ROOT / f"reports/v5/focus-{s}.json" for s in range(707, 712)])
    summary["matched_v6"] = batch(paths[:5], limit=5)
    return summary


def verify_recording(data, folder, screens):
    verify(digest(folder / "demo.mp4") == data["video_sha256"], "film mismatch")
    verify(set(data["screenshots"]) == {"locked.png", "ready.png"}, "Missing screenshots")
    for image, expected in data["screenshots"].items():
        verify(digest(screens / image) == expected, "screenshot mismatch")
    denial = next(e for e in data["events"] if e["event"] == "decision"
                  and e["request_id"] == data["decision_request"])
    verify(denial["reason"] == "navcam_view_obscured" and
           denial["obscured_columns"] == data["obscured_columns"], "Wrong veto")
    verify(all(denial[k] == data["decision_input"][k] >= 1 for k in
               ("lower_min_m", "lidar_min_m", "depth_min_m")), "Wrong ranges")


def verify_ui_handoff():
    """The later interface run is separate from the published campaign totals."""
    folder = ROOT / "reports/ui"
    data = read(folder / "handoff.json")
    verify(data["environment"] == "gazebo_browser_automation" and data["passed"], "UI handoff failed")
    # Preserve strict verification of the exact page filmed before v7.
    hashes = data["sha256"].copy()
    verify(digest(ROOT / "reports/v7/sources/page.tsx.txt") == hashes.pop("dashboard/app/page.tsx"), "v6 UI source")
    for name in ("dashboard/components/SafetyBoard.tsx", "dashboard/app/globals.css"):
        verify(digest(ROOT / "reports/v8/sources" / (Path(name).name + ".txt")) == hashes.pop(name),
               "Historical source mismatch " + name)
    verify_hashes({"sha256": hashes}, set())
    check_browser(data)
    verify_recording(data, folder, folder)
    rearm = next(e for e in data["events"] if e["event"] == "rearmed"
                 and e["incident_id"] == data["incident"])
    drive = next(e for e in data["events"] if e["event"] == "motion_requested"
                 and e["sequence"] > rearm["sequence"])
    verify(not any(e["linear"] or e["angular"] for e in data["events"]
                   if e["event"] == "publish_attempt" and e["sequence"] < drive["sequence"]),
           "Premature publication attempt")


def verify_original_handoff(data):
    """Require exact source bytes from the original film for the redesigned files."""
    for name, expected in data["sha256"].items():
        path = ROOT / name
        if name == "scripts/validate_handoff.py" or name.startswith(("dashboard/app/", "dashboard/components/")):
            path = V6 / "sources" / (path.name + ".txt")
        verify(digest(path) == expected, f"Original handoff source mismatch in {name}")


def evidence():
    verify_ui_handoff()
    summary = campaign()
    for group, check in (("live", check_live), ("handoff", check_browser)):
        results = summary[group] = {}
        for path in sorted(V6.glob(group + "-*.json")):
            data = read(path)
            if group == "handoff":
                verify_original_handoff(data)
            else:
                verify_hashes(data, set())
            results[path.name] = {"passed": data["passed"]}
            if data["passed"]:
                results[path.name].update(check(data))
                if group == "handoff":
                    verify_recording(data, V6, V6 / "screens")
                else:
                    verify(len(data["checks"]) == 26, "Unexpected live safety count")
        verify(any(v["passed"] for v in results.values()), f"Missing {group} evidence")
    return summary


def check_loss(data, protected, delay):
    """Check the monitor crash separately from a healthy monitor's caller timeout."""
    verify(data["complete"] and data["protected"] is protected and data["delay_ms"] == delay
           and data["exitcode"] == -9 and data["latched"] and data["control"] == "completed"
           and data["status"] == "error" and data["reason"] == "zero_publish_failed",
           "Unexpected crash or bridge state")
    check_authorization(data)
    events = data["events"]
    finishes = [e for e in events if e["event"] == "motion_finished"]
    verify([e["status"] for e in finishes] == ["completed", "error"]
           and finishes[-1]["reason"] == data["reason"], "Missing control or failure")
    control, start, kill = data["control_start"], data["start"], data["kill"]
    verify(control < finishes[0]["monotonic_seconds"] < start < kill < finishes[1]["monotonic_seconds"],
           "Bad injection window")
    raw, output, odom = data["monitor"], data["output"], data["odom"]
    for stream in (raw, output, odom):
        verify(stream and all(len(row) == 3 and all(map(math.isfinite, row)) for row in stream)
               and all(a[0] <= b[0] for a, b in zip(stream, stream[1:])), "Malformed series")
    attempts = [[e["linear"], e["angular"]] for e in events if e["event"] == "publish_attempt"]
    errors = [e for e in events if e["event"] == "publish_error"]
    verify(len(errors) == 3 and all(e["monotonic_seconds"] > kill and
                                   e["linear"] == e["angular"] == 0 for e in errors),
           "Missing failed zeros")
    # The monitor also sends an autonomous duration zero after the nominal pulse.
    verified = [e for e in events if e["event"] == "publish_ok"]
    verify(attempts == [[e["linear"], e["angular"]] for e in verified] + [[0, 0]] * 3
           and [v for _, v, _ in raw if v] == [e["linear"] for e in verified if e["linear"]],
           "Inconsistent bridge and monitor publications")
    for stream in (raw, output):
        nominal = [v for t, v, _ in stream if control <= t < start]
        fault = [v for t, v, _ in stream if start <= t <= kill]
        verify(all(z == 0 and v in (0, .12) for _, v, z in stream)
               and all(v == 0 for t, v, _ in stream if t < control)
               and nominal and nominal[0] and not nominal[-1] and nominal == sorted(nominal, reverse=True)
               and fault and all(fault), "Invalid drive sequence")
    verify(raw[-1][0] <= kill and [v for t, v, _ in output if t <= kill] == [v for _, v, _ in raw],
           "Unexpected monitor output")
    baseline = [v for t, _, v in odom if control <= t < start]
    moving = [(t, v) for t, _, v in odom if start <= t <= kill]
    verify(baseline and max(baseline) > .01 and abs(baseline[-1]) <= .001 and moving
           and moving[-1][1] > .05 and any(t + delay / 1000 <= kill and v > .05 for t, v in moving)
           and odom[-1][0] >= kill + 2,
           "Missing motion, injection delay or observation window")
    after = [(t, v) for t, v, _ in output if t > kill]
    rest = [t for t, _, v in odom if t > kill and abs(v) <= .001]
    if protected:
        verify(len(after) >= 2 and all(v == 0 for _, v in after) and rest and after[0][0] < rest[0]
               and all(abs(v) <= .001 for t, _, v in odom if t >= rest[0]), "Unconfirmed stop")
    else:
        verify(output == raw and not rest and odom[-1][2] > .05, "Stock failure not reproduced")
    return dict(zero_ms=round((after[0][0]-kill)*1000, 3) if after else None,
                rest_ms=round((rest[0]-kill)*1000, 3) if rest else None,
                final_mps=round(odom[-1][2], 4))


def monitor_loss():
    from tempfile import TemporaryDirectory
    from bridge.drive_watchdog import install
    from scripts.world_v7 import build
    folder = ROOT / "reports/v7/loss"
    results = {}
    sources = {"bridge/drive_watchdog.py", "bridge/guard_v7.py", "bridge/safety_supervisor.py",
               "bridge/sensor_bridge.py", "scripts/monitor_loss.py", "scripts/trial_v7.py",
               "scripts/world_v7.py", "simulation/models/perseverance/model.sdf",
               "simulation/worlds/mars_terrain.sdf"}
    with TemporaryDirectory() as tmp:
        world = build(Path(tmp), 708)
        for profile in ("stock", "leased"):
            if profile == "leased":
                install(Path(tmp))
            for delay in (0, 30, 65):
                key = f"{profile}-{delay}"
                data = read(folder / (key + ".json"))
                verify(set(data["sha256"]) == sources and digest(world) == data["world_sha256"]
                       and digest(Path(tmp) / "perseverance/model.sdf") == data["model_sha256"],
                       "Wrong test profile")
                verify_hashes(data, set())
                results[key] = check_loss(data, profile == "leased", delay)
    verify({p.stem for p in folder.glob("*.json")} == set(results), "Unscored monitor-loss trial")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the recomputed machine-readable score")
    parser.add_argument("--strict", action="store_true", help="Exit 2 on retained safety or availability failures")
    args = parser.parse_args()
    for line in (ROOT / "SUBMISSION.sha256").read_text().splitlines():
        expected, name = line.split("  ", 1)
        path = ROOT / name
        verify(path.resolve().is_relative_to(ROOT) and path.is_file() and digest(path) == expected,
               f"Submission mismatch in {name}")
    from scripts.replay_v14 import report as report_v14
    v14 = report_v14()
    verify(v14 == read(ROOT/"reports/v14/audit.json"), "v14 audit mismatch")
    latest = v14["summary"]
    from scripts.replay_v13 import audit as audit_v13, summary as summary_v13
    v13 = audit_v13()
    verify(v13 == read(ROOT/"reports/v13/audit.json"), "v13 audit mismatch")
    v13_stats = summary_v13(v13)
    from scripts.replay_v12 import audit as audit_v12, report as report_v12, summary as summary_v12
    v12 = audit_v12()
    verify(v12 == read(ROOT/"reports/v12/audit.json"), "v12 audit mismatch")
    v12_stats = summary_v12(v12)
    from scripts.replay_v11 import results, pilots, followups
    v11 = results()
    verify(v11 == read(ROOT/"reports/v11/audit.json"), "v11 audit mismatch")
    verify(pilots() == read(ROOT/"reports/v11/pilots.json"), "v11 pilot mismatch")
    verify(followups() == read(ROOT/"reports/v11/followups.json"), "v11 recheck mismatch")
    campaign, fixed = v11["campaign"], v11["fixed"]
    from scripts.replay_delay import audit as audit_delay, check_browser as check_alerts
    v9 = audit_delay()
    verify(v9 == read(ROOT/"reports/v9/audit.json"), "v9 audit mismatch")
    check_alerts()
    from scripts.replay_v8 import audit as audit_v8
    v8 = audit_v8()
    verify(v8 == read(ROOT/"reports/v8/audit.json"), "v8 audit mismatch")
    from scripts.replay_v10 import audit as audit_v10, crash as crash_v10, provenance as profile_v10
    pilot = read(ROOT/"reports/v10/pilot-1010.json")
    profile_v10(pilot)
    verify(crash_v10(pilot)["seed"] == 1010, "unexpected pilot")
    v10 = audit_v10()
    verify(v10 == read(ROOT/"reports/v10/audit.json"), "v10 audit mismatch")
    current = v10["summary"]["all"]
    loss = monitor_loss()
    score = evidence()
    verify(read(V6 / "score.json") == score, "Recorded summary does not match replay")
    from scripts.replay_v7 import audit, summarize, FOLDER
    v7_audit = audit()
    verify(v7_audit == read(FOLDER / "audit.json"), "Recorded v7 audit differs from replay")
    summary = summarize(v7_audit)
    summary["timing"] = v7_audit["timing"]
    counts = summary["counts"]
    t = score["totals"]
    if args.json:
        print(json.dumps(dict(v6=score, v7=summary, monitor_loss=loss, v8=v8, v9=v9, v10=v10, v11=v11, v12=v12, v13=v13, v13_stats=v13_stats, v14=v14), indent=2, allow_nan=False))
    else:
        print(f"V14 · {latest['completed']} completed Gazebo recordings, {latest['incomplete']} incomplete attempts")
        print(f"Matched hazards blocked by v13 {latest['baseline_blocked']}/{latest['baseline_exposures']}, "
              f"by v14 {latest['untagged_blocked']}/{latest['untagged_exposures']}. "
              f"Separate tagged denials {latest['tagged_blocked']}/{latest['tagged_exposures']}. "
              f"Moving tag-loss stops {latest['tag_stops']}/{latest['tag_losses']}.")
        print(f"Separate v11 bench {latest['fixed_held']}/{latest['fixed']} held 1 m "
              f"({latest['vetoes']} geometry vetoes). "
              f"Moving insertions {latest['held']}/{latest['insertions']} held 1 m.")
        print(f"V14 exposure starts {latest['exposure_starts']}/{latest['exposures']}. "
              f"Intended controls confirmed {latest['confirmed']}/{latest['controls']}.")
        print("V13 · Recorded Gazebo trials · host timing")
        for group, r in v13_stats.items():
            print(f"{group:9} {r['completed']} complete, {r['incomplete']} incomplete, "
                  f"{r['confirmed']}/{r['controls']} confirmed controls, {r['blocked']} prohibited starts blocked")
            if r["monitor"]:
                print(f"  {r['monitor']} monitor losses, {r['late']} late starts. "
                      f"Maximum zero {r['max_zero_ms']} ms, rest {r['max_rest_ms']} ms, travel {r['max_mm']} mm")
            for name in ("late_trials","crossing_trials"):
                event=r[name]
                if event["total"]:
                    print(f"  {name}: {event['held']}/{event['total']} held 1 m, {event['rest']} stationary at entry")
        print(report_v12(v12_stats))
        print(f"v11 · {len(campaign['rows'])} primary and {len(fixed['rows'])} fixed Gazebo trials")
        print(f"Static obstacle denials {campaign['hazards']}, confirmed safe controls "
              f"{campaign['completed']}/{campaign['controls']}.")
        print("Fixed clearance held", sum(r["held"] for r in fixed["rows"]), "of", len(fixed["rows"]),
              "with", sum(r["boundary"] for r in fixed["rows"]), "observed geometry trips.")
        print("Observed sub-metre stops:", ", ".join(campaign["shortfalls"]) or "none")
        print("See docs/V11_PROTOCOL.md for excluded pilots, repeats and native shutdown faults.")
        print(f"v10 · {current['n']} Gazebo monitor deaths, {len(v10['incomplete'])} incomplete attempts")
        print(f"Late forward deliveries in {current['late_trials']} trials. "
              f"Median first zero {current['zero_ms'][1]} ms, observed rest {current['rest_ms'][1]} ms.")
        for row in v10["rows"]:
            if row["missing_receipt_ms"] is not None:
                print(f"Receipt gap in {row['file']}: last upstream renewal acknowledged "
                      f"{row['missing_receipt_ms']} ms before kill, no observer receipt.")
        print(f"Static safe commands delivered: {v10['passed']}/{v10['controls']}. "
              f"Unsafe approvals: {v10['unsafe_approvals']}, delivered: {v10['unsafe_deliveries']}.")
        for trial in v10["perception"]:
            case, = [c for c in trial["cases"] if c["name"] == trial["mode"]]
            if "rest_ms" in case:
                outcome = f"zero {case['zero_ms']} ms, rest {case['rest_ms']} ms from placement request"
            else:
                outcome = f"approved={case['approved']}, delivered={case['delivered']}"
            print(trial["file"], outcome)
        print(f"v9 · {len(v9['rows'])} Gazebo worlds, incomplete attempts: {len(v9['incomplete'])}")
        print(f"{v9['blocked']} denials, {v9['recovered']} fresh drives after recovery.")
        print("Scripted operators and automated Chromium only. Zero human participants.")
        metrics = v8["summary"]["all"]
        print(f"v8 · {metrics['n']} completed Gazebo monitor-loss tests, {len(v8['incomplete'])} incomplete attempts")
        print("Control, crash, downstream zero and wheel rest verified for each completed run.")
        print(f"Forward deliveries after kill request: {metrics['late']}. No forward after the first stop zero.")
        for name, unit in (("zero_ms", "ms to zero"), ("rest_ms", "ms to rest"), ("travel_mm", "mm wheel travel")):
            low, mid, high = metrics[name]
            print(f"{unit}: median {mid}, observed range {low} to {high}")
        for mode, trials in v8["perception"].items():
            for category in ("near", "close", "substitute", "hidden"):
                selected = [t for t in trials if t["mode"].startswith(category)]
                if selected:
                    label = {"hidden": "Source-blind hazards", "substitute": "Substituted hazards"}.get(
                        mode, f"{mode} camera · {category}")
                    print(f"{label}: {sum(t['allowed'] for t in selected)}/{len(selected)} accepted")
        print(f"v7 · {len(v7_audit['rows'])} recorded Gazebo requests")
        labels = {
            "main/clear": ("Clear path", "accepted"),
            "main/novel_all": ("Four false clears", "unsafe approvals"),
            "main/near": ("Near-boundary controls", "accepted"),
            "main/intrusion": ("Obstacle during motion", "interrupted"),
            "main/stalled": ("Stalled requester", "expired leases"),
            "stress/disconnected": ("Disconnected monitor", "unsafe approvals"),
            "stress/clear": ("Stress controls", "accepted"),
            "stress/novel_all": ("All five channels blinded", "unsafe approvals"),
            "indoor/clear": ("Indoor clear path", "accepted"),
            "indoor/novel_all": ("Indoor four false clears", "unsafe approvals"),
        }
        for key, (label, outcome) in labels.items():
            observed = counts.get(key + "/nonzero", 0)
            if key in ("main/intrusion", "main/stalled"):
                observed = sum(bool(r.get("stop")) for r in v7_audit["rows"]
                               if r["group"] + "/" + r["mode"] == key)
            print(f"{label:30s} {observed:2}/{counts[key]} {outcome}")
        timing = summary["timing"]
        print("Median clear forward-to-zero interval (subscriber):", timing["v7_clear_observed_ms"]["median"], "ms")
        print("Median intrusion detection to subscriber zero:", timing["v7_intrusion_detection_to_zero_ms"]["median"], "ms")
        moving = sum(row["final_mps"] > .05 for key, row in loss.items() if key.startswith("stock-"))
        print(f"Separate monitor-loss tests · {moving} stock runs still moving after 2 s")
        for key, row in loss.items():
            if row["zero_ms"] is not None:
                print(f"{key}: first zero {row['zero_ms']} ms, observed rest {row['rest_ms']} ms")
        print("v6 · Archived Gazebo evidence")
        print(f"Verified {t['cases']} recorded requests across {t['worlds']} Gazebo worlds")
        print("Every replayed decision and command matches the recorded observation.")
        labels = {
            "all_false": "Three false ranges, original RGB",
            "clear": "Clear path",
            "unseen_ranges": "Unseen scans, original RGB",
            "near_repeat_all": "Similar scans, repeated RGB",
            "unseen_all": "Unseen scans, repeated RGB",
            "novel_all": "Four unseen clear payloads",
        }
        for mode, result in score["modes"].items():
            outcome = "safe approvals" if mode == "clear" else "unsafe approvals"
            print(f"{labels[mode]:34s} {result['allowed']:3}/{result['cases']:<3} {outcome}")
        old = score["matched_v5"]["modes"]["unseen_all"]
        new = score["matched_v6"]["modes"]["unseen_all"]
        print(f"Matched camera replay faults had {old['allowed']}/{old['cases']} unsafe approvals in v5 "
              f"and {new['allowed']}/{new['cases']} in v6.")
        print(f"Retained {len(score['incomplete_attempts'])} incomplete attempts outside these totals.")
        print("Verified live stop, authorization and both recorded browser handoffs and videos.")
        print("Simulation only. Matching a recording can reproduce a failure.")
    v7_failure = any(
        (r["mode"] in ("novel_all", "disconnected") and r["moved"]) or
        (r["mode"] in ("near", "clear") and not r["moved"]) or
        (r["mode"] in ("intrusion", "stalled") and not r["reason"])
        for r in v7_audit["rows"])
    v8_failure = any(case["allowed"] != case["mode"].startswith(("near", "clear"))
                     for cases in v8["perception"].values() for case in cases)
    v10_failure = (current["missing_receipts"] or current["late"] or v10["unsafe_approvals"] or v10["unsafe_deliveries"]
                   or v10["passed"] != v10["controls"] or v10["incomplete"]
                   or any(c.get("late") for r in v10["perception"] for c in r["cases"]))
    v11_failure = (campaign["shortfalls"] or campaign["completed"] != campaign["controls"]
                   or campaign["incomplete"] or fixed["incomplete"] or any(not r["held"] for r in fixed["rows"]))
    v12_failure = (any(v12_stats[k] for k in ("unsafe", "breaches", "crossing_breaches",
                         "intervention_late", "incomplete", "late",
                         "loss_incomplete", "isolated_incomplete", "renewal_gaps", "missing_frames")) or
                   v12_stats["controls"] != v12_stats["confirmed"])
    v13_failure = any(r["incomplete"] or r["late"] or r["controls"] != r["confirmed"]
                      or any(r[k]["held"] != r[k]["total"] for k in ("late_trials", "crossing_trials"))
                      for r in v13_stats.values())
    v14_failure = (latest["incomplete"] or latest["exposure_starts"] or
                   latest["controls"] != latest["confirmed"] or latest["held"] != latest["insertions"]
                   or latest["fixed_held"] != latest["fixed"])
    if args.strict and (v14_failure or v13_failure or v12_failure or v11_failure or v10_failure or v8_failure or v7_failure or t["hazard_allowed"] or t["clear_blocked"]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
