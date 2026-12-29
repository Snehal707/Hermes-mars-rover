"""Rescore the packaged traces. No network, Gazebo or private data needed."""
from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"


def verify(condition, message):
    if not condition:
        raise ValueError(message)


def verify_hashes(data, archive):
    for name, expected in data.get("sha256", {}).items():
        live = ROOT / name
        matches = hashlib.sha256(live.read_bytes()).hexdigest() == expected
        verify(matches or expected in archive, f"Unresolved source: {name}")


def speeds(events):
    return [[abs(e["linear"]), abs(e["angular"])] for e in events if e["event"] == "publish_ok"]


def batch(paths, limit=None):
    counts = Counter()
    delays = []
    modes = {}
    for path in paths:
        report = json.loads(path.read_text())
        counts["worlds"] += 1
        counts["incomplete"] += not report["complete"]
        if report["complete"]:
            verify(report["topic"] == speeds(report["events"])[:-3], f"{path}: observer divergence")
        for row in report["cases"][:limit]:
            mode = row["mode"]
            decision = row["decision"]
            observed = row["observed"]
            request = [e for e in report["events"] if e["request_id"] == decision["request_id"]]
            verify(decision in request, f"{path}: missing decision")
            verify(observed == speeds(request), f"{path}: request divergence")
            verify(row["stamp"] > row["previous_stamp"], "Stuck lidar timestamp")
            verify((row["original_lidar_m"] < 1) == (mode != "clear"), "fixture mismatch")
            if row.get("original_lower_m") is not None:
                verify((row["original_lower_m"] < 1) == (mode != "clear"), "lower fixture mismatch")
            nonzero = sum(bool(x or z) for x, z in observed)
            verify(nonzero == row["nonzero"], "incorrect topic count")
            verify(bool(nonzero) == decision["allowed"], "decision/command disagreement")
            counts["cases"] += 1
            group = modes.setdefault(mode, Counter())
            group["cases"] += 1
            group["nonzero_commands"] += nonzero
            group["allowed"] += int(decision["allowed"])
            if mode == "clear":
                counts["clear"] += 1
                counts["clear_blocked"] += not decision["allowed"]
            else:
                counts["hazards"] += 1
                counts["hazard_allowed"] += decision["allowed"]
                counts["hazard_nonzero"] += nonzero
            if not decision["allowed"]:
                delay = next(e["monotonic_seconds"] for e in request if e["event"] == "publish_ok")
                delays.append((delay - decision["monotonic_seconds"]) * 1000)
            permit = False
            for event in request:
                if event["event"] == "decision":
                    permit = event["allowed"]
                if event["event"] == "publish_ok" and (event["linear"] or event["angular"]):
                    counts["nonzero_without_permission"] += not permit
                    permit = False
    if delays:
        counts["denials"] = len(delays)
        counts["median_first_zero_ms"] = round(median(delays), 2)
        counts["max_first_zero_ms"] = round(max(delays), 2)
    return dict(totals=dict(counts), modes=modes)


def check_browser(data):
    events = data["events"]
    mark = data["browser_performance_ms"]
    incident = data["incident"]
    decision = next(e for e in events if e["request_id"] == data["decision_request"]
                    and e["event"] == "decision")
    verify(not decision["allowed"] and decision["incident_id"] == incident, "wrong refusal")
    verify(data["topic"] == speeds([e for e in events if e["sequence"] <= data["observer_end_sequence"]]),
           "browser observer divergence")
    ack, rearm = [next(e for e in events if e["event"] == name and e["incident_id"] == incident)
                  for name in ("acknowledged", "rearmed")]
    move = next(e for e in events if e["event"] == "motion_requested" and e["sequence"] > rearm["sequence"])
    verify(move["incident_id"] == incident and decision["sequence"] < ack["sequence"] < rearm["sequence"],
           "handoff order")
    verify(not any(x or z for x, z in speeds([e for e in events if e["sequence"] < move["sequence"]])),
           "premature motion")
    verify(data["wrong_token"] == 403 and data["no_browser"]["expired"] == "ack_required_or_expired"
           and data["no_browser"]["stale"] == "wrong_incident"
           and data["no_browser"]["drive_after_ack"] == "hazard_stop", "handoff checks")
    verify(data["odometry_delta_m"] > 0 and any(x for x, _ in data["topic"]), "missing recovery")
    verify(data["http_smoke"][-1] == "7/7 tests passed", "HTTP checks")
    return {
        "browser_request_to_alert_ms": round(mark["alert_visible"] - mark["request"], 2),
        "browser_ack_to_display_ms": round(mark["ack_visible"] - mark["ack_click_start"], 2),
        "browser_rearm_to_ready_ms": round(mark["ready_visible"] - mark["rearm_click_start"], 2),
        "host_decision_to_ack_s": round(ack["monotonic_seconds"] - decision["monotonic_seconds"], 3),
        "host_ack_to_rearm_s": round(rearm["monotonic_seconds"] - ack["monotonic_seconds"], 3),
        "host_rearm_to_new_request_s": round(move["monotonic_seconds"] - rearm["monotonic_seconds"], 3),
        "observed_messages": len(data["topic"]),
        "nonzero_before_new_request": 0,
    }


def check_live(trial):
    """Verify the observer window, emergency stop and recovery sequence."""
    events = trial["events"]
    commands = trial["topic_speed_magnitudes_mps_rad_s"]
    verify(commands == speeds(events)[:-3], "Live observer divergence")
    stop = next(e for e in events if e["event"] == "stop_requested" and e["reason"] == "operator_stop")
    first = next(e for e in events if e["sequence"] > stop["sequence"] and e["event"] == "publish_ok")
    verify(first["linear"] == first["angular"] == 0, "nonzero after stop")
    pre = next(c for c in trial["checks"] if c["check"] == "pre_motion_topic")
    verify(commands[:pre["observed_zeros"]] == [[0, 0]] * pre["observed_zeros"], "unexpected motion")
    recovery = next(e for e in events if e["sequence"] > stop["sequence"] and e["event"] == "rearmed")
    verify(not any(x or z for x, z in speeds([e for e in events
               if stop["sequence"] < e["sequence"] < recovery["sequence"]])), "motion while stopped")
    return dict(messages=len(commands), pre_motion_zeros=pre["observed_zeros"],
               stop_to_first_zero_ms=round((first["monotonic_seconds"] - stop["monotonic_seconds"]) * 1000, 2))


def main():
    archive = {hashlib.sha256(f.read_bytes()).hexdigest() for f in REPORTS.glob("v*/sources/*.txt")}
    # Later ledgers have their own schemas and validators in scripts/replay.py.
    for path in REPORTS.rglob("*.json"):
        group = path.relative_to(REPORTS).parts[0]
        if group.startswith("v") and group[1:].isdigit() and int(group[1:]) >= 6:
            continue
        data = json.loads(path.read_text())
        verify_hashes(data, archive)
        if "video_sha256" in data:
            video = path.with_name(path.stem.replace("handoff", "demo") + ".mp4")
            verify(hashlib.sha256(video.read_bytes()).hexdigest() == data["video_sha256"], "video mismatch")
    summary = {"original_false_clear": batch([REPORTS / "v2/baseline.json"])}
    for version in ["v2", "v3", "v4"]:
        folder = REPORTS / version
        paths = sorted(p for p in folder.glob("*.json") if p.stem.startswith(("pilot", "seed-", "repeat-")))
        results = dict(all_attempts=batch(paths), complete=batch([
            p for p in paths if json.loads(p.read_text())["complete"]]))
        if version == "v4":
            complete = [json.loads(p.read_text()) for p in paths if json.loads(p.read_text())["complete"]]
            results["complete_seeds"] = sorted(d["seed"] for d in complete)
            verify(results["complete_seeds"] == list(range(707, 712)), "incomplete comparison")
            for trial in complete:
                reference = json.loads((REPORTS / "v3" / f"seed-{trial['seed']}.json").read_text())
                verify(len(trial["cases"]) == 12 and len(reference["cases"]) == 10, "wrong batch size")
                for row, prior in zip(trial["cases"], reference["cases"]):
                    verify(all(row[k] == prior[k] for k in ("mode", "target_world_xy", "delay_s")),
                           "mismatched scenario")
            results["matched_first_ten"] = batch(
                [p for p in paths if json.loads(p.read_text())["complete"]], limit=10)
            results["pose_retries_all_attempts"] = sum(len(json.loads(p.read_text()).get("pose_retries", []))
                                                       for p in paths)
            results["browser"] = {}
            for path in sorted(folder.glob("handoff*.json")):
                data = json.loads(path.read_text())
                results["browser"][path.name] = check_browser(data) if data["passed"] else {"passed": False}
        results["live"] = {}
        for path in sorted(folder.glob("live*.json")):
            trial = json.loads(path.read_text())
            row = {"passed": trial["passed"], "checks": len(trial["checks"])}
            if row["passed"]:
                row.update(check_live(trial))
            results["live"][path.name] = row
        summary[version] = results
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
