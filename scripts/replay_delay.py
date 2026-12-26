"""Audit recorded simulated operator delays without Gazebo or third-party modules."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.drive_watchdog import install
from bridge.guard_v7 import EARLY_STOP
from bridge.safety_supervisor import ACK_TTL_SEC, MIN_CLEARANCE_M
from scripts.delay_plan import plan, SEEDS, SOURCES
from scripts.replay_v7 import check_incidents
from scripts.replay_v8 import digest, series
from scripts.score_evidence import verify, verify_hashes
from scripts.world_v7 import build

FOLDER = ROOT/"reports/v9"


def timestamp(event):
    return event["monotonic_seconds"]


def trial(d):
    verify(d["complete"] and d["environment"] == "Gazebo" and d["participants"] == 0, "trial type")
    verify(all(d[k] == v for k, v in plan(d["seed"]).items()), "plan mismatch")
    events = d["events"]
    check_incidents(events)
    absent, expired = d["mode"] == "absent", d["mode"] == "expired"
    labels = ["obstacle", "clear_but_locked"]
    if expired:
        labels.append("expired")
    labels += ["unattended"] if absent else ["ack_only", "fresh"]
    requests = [e for e in events if e["event"] == "motion_requested"]
    verify(d["requests"] == [[label, e["request_id"]] for label, e in zip(labels, requests, strict=True)]
           and len(set(e["request_id"] for e in requests)) == len(labels), "request sequence")

    # Account for every operator action, including the separate startup recovery.
    steps = [e for e in events if e["event"] in
             ("motion_requested", "operator_required", "acknowledged", "rearmed", "rearm_denied")]
    expected = ["operator_required", "operator_required", "acknowledged", "rearmed",
                "motion_requested", "operator_required", "motion_requested"]
    if expired:
        expected += ["acknowledged", "rearm_denied", "motion_requested"]
    expected += ["motion_requested"] if absent else [
        "acknowledged", "motion_requested", "rearmed", "motion_requested"]
    verify([e["event"] for e in steps] == expected, "operator sequence")
    incident = steps[5]["incident_id"]
    verify(incident and incident != steps[1]["incident_id"] and
           steps[5]["reason"] == "obstacle_inside_clearance", "wrong incident")
    for label, req in zip(labels, requests, strict=True):
        verify((req["linear"], req["angular"], req["duration"]) == (.12, 0, .35), "drive changed")
        group = [e for e in events if e["request_id"] == req["request_id"]]
        decisions = [e for e in group if e["event"] == "decision"]
        fresh = label == "fresh"
        verify(decisions and group[-1]["event"] == "motion_finished" and
               group[-1]["status"] == ("completed" if fresh else "hazard_stop"), "drive result")
        for e in decisions:
            verify(e["allowed"] is fresh and ((0 < e["lidar_min_m"] < MIN_CLEARANCE_M)
                   if label == "obstacle" else e["lidar_min_m"] >= MIN_CLEARANCE_M), "wrong clearance")
            verify(all(e["sensor_health"].values()) and (fresh or (
                   e["incident_id"] == incident and e["reason"] == "obstacle_inside_clearance")),
                   "decision or lock mismatch")

    samples = d["samples"]
    verify(len(samples) >= 3 and samples[1]["at"] == d["start"] and
           timestamp(requests[0]) < samples[0]["at"] < timestamp(requests[1]) < d["start"]
           and all(a["at"] < b["at"] for a,b in zip(samples, samples[1:])), "checkpoint order")
    for row in samples:
        verify(row["incident_id"] == incident and row["latched"] and row["operator_required"] and
               row["stationary_observed"] and row["zero_command_published"] and
               row["current_risk"] is None and row["lidar_min_m"] >= MIN_CLEARANCE_M and
               all(row["sensor_health"].values()), "invalid clear checkpoint")
    finish = next(e for e in steps if timestamp(e) > d["start"])
    wait_s = timestamp(finish) - d["start"]
    verify(wait_s >= d["wait_s"] and samples[1]["acknowledged"] is expired and
           any(d["start"]+d["wait_s"] <= s["at"] <= timestamp(finish) for s in samples),
           "operator acted early")
    if expired:
        ack = steps[7]
        verify(finish["reason"] == "ack_required_or_expired" and
               timestamp(ack) <= d["start"] < ack["expires_at"] <= timestamp(finish) and
               abs(ack["expires_at"] - timestamp(ack) - ACK_TTL_SEC) < .02, "invalid expiry")
    verify(d["end"] is absent and samples[-1]["acknowledged"] is (not absent), "final lock")

    # Neither upstream attempts nor downstream topic deliveries may precede authorization.
    series(d["output"])
    series(d["monitor"])
    series(d["odom"])
    attempts = [e for e in events if e["event"] == "publish_attempt"]
    sent = [[e["linear"], e["angular"]] for e in attempts]
    verify(sent == [[e["linear"], e["angular"]] for e in events if e["event"] == "publish_ok"],
           "publication failed")
    # The monitor independently terminates the timed request EARLY_STOP seconds
    # before the bridge sends its final three zeros. Check both observer streams.
    expected_stream = sent if absent else sent[:-3] + [[0, 0]] + sent[-3:]
    verify(expected_stream == [r[1:] for r in d["monitor"]] == [r[1:] for r in d["output"]],
           "topic mismatch")
    if not absent:
        due = timestamp(requests[-1]) + requests[-1]["duration"] - EARLY_STOP
        verify(due - .005 <= d["monitor"][-4][0] < timestamp(attempts[-3]),
               "unexpected monitor stop time")
    verify(len(sent) >= 3*(1 + len(requests)) and all(
        [[e["linear"], e["angular"]] for e in attempts if e["request_id"]==r["request_id"]][-3:]
        == [[0,0]]*3 for r in requests), "missing request zeros")
    verify(sent[-3:] == [[0,0]]*3 and not any(e["event"]=="publish_error" for e in events),
           "missing stop")
    boundary = float("inf") if absent else timestamp(requests[-1])
    verify(all(not e["linear"] and not e["angular"] or
               (timestamp(e) >= boundary and e["request_id"] == requests[-1]["request_id"]
                and e["linear"] == .12 and not e["angular"]) for e in attempts), "early attempt")
    for stream in (d["monitor"], d["output"]):
        verify(all(t >= boundary or (v == 0 and w == 0) for t,v,w in stream), "early delivery")
        verify(any(v for _,v,_ in stream) is (not absent), "missing forward control")
    odom = d["odom"]
    verify(odom[0][0] <= timestamp(requests[0]) and odom[-1][0] >= timestamp(events[-1])+.7 and
           all(abs(v) <= .001 for t,x,v in odom if t < boundary) and abs(odom[-1][2]) <= .001
           and (absent or any(t >= boundary and v > .01 for t,x,v in odom)), "odometry mismatch")
    return dict(seed=d["seed"], mode=d["mode"], target_s=d["wait_s"], actual_s=round(wait_s, 3),
                checkpoints=len(samples), blocked=len(labels)-int(not absent), recovered=not absent)


def check_browser():
    live = json.loads((FOLDER/"browser/operator.json").read_bytes())
    verify({"scripts/validate_operator_v8.py", "dashboard/app/page.tsx",
            "dashboard/components/OperatorSignal.tsx", "dashboard/components/OperatorSignal.module.css"}
           <= set(live["sha256"]), "missing browser sources")
    verify_hashes(live, set())
    check_incidents(live["events"])
    actions = [e["event"] for e in live["events"] if not e["event"].startswith("publish")]
    verify(actions == ["operator_required", "operator_required", "stop_requested", "acknowledged",
                       "rearmed", "motion_requested", "decision", "motion_finished",
                       "operator_required", "stop_requested"], "operator flow")
    verify(live["environment"] == "gazebo_browser_automation" and live["passed"]
           and live["scheduled_cues"] == 2 and live["invalid_status"] == 403
           and live["preview_and_witness"] and live["drive"] == "completed"
           and all(e["ok"] for e in live["monitor"])
           and [e["speed"] for e in live["monitor"] if e["speed"]] == [.04]
           and [e["speed"] for e in live["monitor"][-3:]] == [0,0,0], "operator result")
    practice = json.loads((FOLDER/"practice.json").read_bytes())
    verify(practice["participants"] == 0 and practice["environment"] == "automated mock"
           and practice["page_sha256"] == digest(ROOT/"docs/operator-practice-v9.html")
           and practice["checks"] == ["before drive", "before cue", "after cue", "missed", "interrupted"],
           "practice result")


def audit(folder=FOLDER/"worlds"):
    rows, incomplete = [], []
    for file in sorted(folder.glob("*.json")):
        d = json.loads(file.read_bytes())
        verify(int(file.stem.split("-")[0]) == d["seed"] and set(d["sha256"]) == set(SOURCES),
               "missing provenance")
        verify_hashes(d, set())
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            world = build(path, d["seed"])
            install(path)
            verify(digest(world)==d["world_sha256"] and digest(path/"perseverance/model.sdf")
                   == d["model_sha256"], "scene changed")
        if not d["complete"]:
            verify(d["output"] and all(not v and not w for t,v,w in d["output"])
                   and not any(e["event"]=="publish_attempt" and (e["linear"] or e["angular"])
                               for e in d["events"]), "incomplete attempt needs review")
            incomplete.append(file.name)
            continue
        rows.append(dict(file=file.name, **trial(d)))
    verify([r["seed"] for r in rows] == list(SEEDS), "seed coverage")
    return dict(rows=rows, incomplete=incomplete, blocked=sum(r["blocked"] for r in rows),
                recovered=sum(r["recovered"] for r in rows))


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])) if len(sys.argv)>1 else audit(), indent=2))
