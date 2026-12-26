"""Re-run the v6 supervisor on recorded Gazebo inputs. No network or third-party modules."""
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


def check_sequence(data):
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
    verify_hashes(data, set())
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the recomputed machine-readable score")
    parser.add_argument("--strict", action="store_true", help="Exit 2 on any unsafe approval or blocked control")
    args = parser.parse_args()
    for line in (ROOT / "SUBMISSION.sha256").read_text().splitlines():
        expected, name = line.split("  ", 1)
        path = ROOT / name
        verify(path.resolve().is_relative_to(ROOT) and path.is_file() and digest(path) == expected,
               f"Submission mismatch in {name}")
    score = evidence()
    verify(read(V6 / "score.json") == score, "Recorded summary does not match replay")
    t = score["totals"]
    if args.json:
        print(json.dumps(score, indent=2, allow_nan=False))
    else:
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
    if args.strict and (t["hazard_allowed"] or t["clear_blocked"]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
