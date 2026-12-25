"""Aggregate counterfactual scoring. No SDK, network, actuator or raw log output."""
import argparse
from bisect import bisect_right
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge.safety_supervisor import MIN_CLEARANCE_M, SafetySample, SafetySupervisor

REVISION = "ede8a34dccb5358e3c344e8420af8953562dd18a"
DATASET = "https://huggingface.co/datasets/carlogrigioni/safe-road-crossing-aw-dataset"
MAX_LAG_NS = 100_000_000


def paths(i):
    return [f"range_{i}.csv", f"camera_stamps{i}.csv", f"bbox_{i:02}.csv", f"tracker{i}.csv"]


def prior(stamps, at):
    i = bisect_right(stamps, at) - 1
    return i if i >= 0 and at - stamps[i] <= MAX_LAG_NS else None


def hypothetical(ranges):
    """Isolate the recorded IR contribution. Other inputs are synthetic clear controls."""
    minimum = min(ranges) if len(ranges) == 4 and all(math.isfinite(x) and x > 0 for x in ranges) else None
    commands = []
    t = [100.0]

    def sample():
        return SafetySample(0, t[0], minimum, t[0], 0, 0, t[0], 4, t[0], lower_min_m=3.0, lower_at=t[0],
                            obscured_columns=0, navcam_at=t[0])

    def sleep(dt):
        t[0] += dt

    # Separate already-armed hypothetical decision per row; never connect this to a device.
    gate = SafetySupervisor(lambda x, z: commands.append((x, z)), sample, clock=lambda: t[0],
                            sleep=sleep, environment="offline_ir_ablation")
    gate.move(0.12, 0, 0.04)
    return any(x or z for x, z in commands)


def experiment(root, i, hashes):
    def rows(name):
        path = root / name
        hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        with path.open(newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    scans, camera, boxes, tracker = map(rows, paths(i))
    times = [int(row["timestamp"]) for row in tracker]
    frames = [int(row["stamp_w"]) for row in camera if row["stamp_w"]]
    if times != sorted(times) or frames != sorted(frames):
        raise ValueError("unsorted recording")
    aligned = len(frames) == len(boxes) and all(int(box[""]) == k for k, box in enumerate(boxes))
    counts = Counter()
    previous = -1
    locked = False
    for row in scans:
        stamp = int(row["timestamp"])
        if stamp <= previous:
            raise ValueError("non-advancing IR timestamp")
        previous = stamp
        ranges = [float(row[f"range_{k}"]) for k in range(4)]
        would_move = hypothetical(ranges)
        # Simulate an unattended operator across the recording. This second
        # counterfactual retains every previous denial until the end.
        locked = locked or not would_move
        frame = prior(frames, stamp) if aligned else None
        # Secondary diagnostic only. A positive box can veto. Absence never proves clearance.
        visible = frame is not None and float(boxes[frame]["bbox"] or 0) > 0
        counts["samples"] += 1
        # Tracker reference is accessed only after both predictions.
        ref = prior(times, stamp)
        if ref is None:
            counts["unscored"] += 1
            continue
        separation = float(tracker[ref]["distance"])
        if not math.isfinite(separation) or separation <= 0:
            counts["unscored"] += 1
            continue
        group = "near" if separation < MIN_CLEARANCE_M else "far"
        counts[group] += 1
        counts[group + ("_retained_block" if locked else "_retained_allow")] += 1
        counts[group + ("_allowed" if would_move else "_blocked")] += 1
        if frame is not None and would_move:
            counts[group + "_allowed_paired"] += 1
            if visible:
                counts[group + "_extra_veto"] += 1
    return dict(experiment=i, camera_alignment=aligned, counts=dict(counts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    hashes = {}
    trials = [experiment(args.directory, i, hashes) for i in range(15)]
    totals = Counter()
    for trial in trials:
        totals.update(trial["counts"])
    print(json.dumps(dict(dataset=DATASET, revision=REVISION, file_sha256=hashes,
                          environment="offline_recorded_IR_synthetic_requests_and_auxiliary_inputs",
                          max_lag_ns=MAX_LAG_NS, totals=dict(totals), recordings=trials),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
