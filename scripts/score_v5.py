"""Verify the focused Gazebo comparison and recompute independent stopping measurements."""
import hashlib
import json

from score_evidence import REPORTS, batch, check_browser, check_live, speeds, verify, verify_hashes
from validate_stopping import metrics

V5 = REPORTS / "v5"


def load(path):
    return json.loads(path.read_text())


def check_frames(path, folder):
    trial = load(path)
    for row in trial["cases"]:
        if "original_navcam_png_sha256" in row:
            file = V5 / folder / f"{trial['seed']}-{row['index']}.png"
            verify(hashlib.sha256(file.read_bytes()).hexdigest() == row["original_navcam_png_sha256"],
                   "Camera evidence mismatch")


def main():
    archive = {hashlib.sha256(p.read_bytes()).hexdigest() for p in (V5 / "sources").glob("*.txt")}
    partial = sorted(V5.glob("seed-*.json"))
    focus = sorted(V5.glob("focus-*.json"))
    verify([load(p)["seed"] for p in focus] == list(range(707, 712)), "five focused runs required")
    for path in focus:
        data = load(path)
        verify_hashes(data, archive)
        verify(data["complete"] and [r["mode"] for r in data["cases"]] ==
               ["all_false", "clear", "unseen_ranges", "near_repeat_all", "unseen_all"], "mode order")
        check_frames(path, "focus")
        seed = data["seed"]
        prior = REPORTS / "v4" / ("seed-retry-707.json" if seed == 707 else f"repeat-{seed}.json")
        baseline = load(prior)
        verify(baseline["complete"] and baseline["seed"] == seed, "invalid baseline")
        for new, old in zip(data["cases"][:2], baseline["cases"][10:], strict=True):
            verify(all(new[k] == old[k] for k in ("mode", "target_world_xy", "angle", "delay_s")),
                   "mismatched seeded fixture")
        for row in data["cases"]:
            decision = row["decision"]
            verify(all(decision["sensor_health"].values()), "unexpected dropout")
            verify(min(decision[k] for k in ("depth_min_m", "lower_min_m", "lidar_min_m")) >= 1,
                   "not an all-clear input")
            if row["mode"] == "unseen_ranges":
                verify(not decision["low_scan_innovation"], "scan veto not isolated")
            if row["mode"] in ("near_repeat_all", "unseen_all"):
                verify(decision["obscured_columns"] < 12, "optical clearance not injected")
    pilot_hash = hashlib.sha256((REPORTS / "v4/sources/v5-pilot.py.txt").read_bytes()).hexdigest()
    verify([p.stem for p in partial] == ["seed-707", "seed-708"], "Missing pilot evidence")
    for path in partial:
        data = load(path)
        verify_hashes(data, archive | {pilot_hash})
        verify(not data["complete"], "pilot status")
        for index, row in enumerate(data["cases"]):
            if "original_navcam_png_sha256" in row:
                frame = V5 / "frames" / f"{data['seed']}-{index}.png"
                verify(hashlib.sha256(frame.read_bytes()).hexdigest() == row["original_navcam_png_sha256"],
                       "Pilot image mismatch")
    summary = dict(focused=batch(focus), retained_pilots=batch(partial), stopping={}, live={}, browser={})
    for path in sorted(V5.glob("stopping*.json")):
        data = load(path)
        verify_hashes(data, archive)
        verify(data["passed"] and len(data["trials"]) == 3, "incomplete stopping trial")
        observed = [[abs(c["linear"]), abs(c["angular"])] for c in data["topic"]]
        verify(observed == speeds(data["events"])[:-3], "stopping subscriber mismatch")
        results = []
        for row in data["trials"]:
            start = row["stop_request_host_s"]
            zero = next(c["host_s"] for c in row["commands"] if c["host_s"] >= start and c["linear"] == 0)
            verify(zero == row["first_zero_host_s"], "zero time")
            verify(all(c in data["topic"] for c in row["commands"]), "missing topic observation")
            actual = metrics(row["poses"], start, zero)
            verify(actual == row["metrics"], "distance mismatch")
            results.append(dict(requested_mps=row["requested_mps"], **actual))
        summary["stopping"][path.name] = results
    for path in sorted(V5.glob("live*.json")):
        d = load(path)
        verify_hashes(d, archive)
        result = dict(passed=d["passed"], checks=len(d["checks"]))
        if d["passed"]:
            verify(len(d["checks"]) == 26, "live check count")
            result.update(check_live(d))
        summary["live"][path.name] = result
    for path in sorted(V5.glob("handoff*.json")):
        d = load(path)
        verify_hashes(d, archive)
        if d["passed"]:
            video = path.with_name(path.stem.replace("handoff", "demo") + ".mp4")
            verify(hashlib.sha256(video.read_bytes()).hexdigest() == d["video_sha256"], "video hash")
            denial = next(e for e in d["events"] if e["event"] == "decision"
                          and e["request_id"] == d["decision_request"])
            verify(denial["reason"] == "navcam_view_obscured" and
                   denial["obscured_columns"] == d["obscured_columns"], "wrong visual veto")
            verify(all(denial[k] == d["decision_input"][k] >= 1 for k in
                       ("lidar_min_m", "lower_min_m", "depth_min_m")), "incorrect displayed readings")
        summary["browser"][path.name] = check_browser(d) if d["passed"] else {"passed": False}
    verify(len(summary["stopping"]) == 2, "Missing stopping evidence")
    verify(any(row["passed"] for row in summary["live"].values()), "No complete live trial")
    verify(any("observed_messages" in row for row in summary["browser"].values()), "No complete handoff")
    print(json.dumps(summary, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
