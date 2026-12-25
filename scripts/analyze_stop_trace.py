"""Offline analysis of independently tracked straight-line stop logs. Never drives hardware."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path


def analyze(rows):
    """Require a shared time base and independent signed position along the travel axis."""
    if len(rows) < 3:
        raise ValueError("Insufficient samples")
    markers = {}
    for i, row in enumerate(rows):
        t, x, v, event = row
        if not all(math.isfinite(value) for value in (t, x, v)):
            raise ValueError("Non-finite measurement")
        if i and not 0 < t - rows[i - 1][0] <= 0.050001:
            raise ValueError("Non-advancing time or sample gap over 50 ms")
        if event:
            if event not in ("request", "brake") or event in markers:
                raise ValueError("Unexpected or duplicate marker")
            markers[event] = i
    request, brake = markers.get("request", -1), markers.get("brake", -1)
    if not 0 < request <= brake < len(rows) - 1 or rows[request][2] <= 0.05:
        raise ValueError("Missing ordered request and brake markers on a moving trace")
    last_moving = max(i for i, row in enumerate(rows) if abs(row[2]) > 0.01)
    rest = last_moving + 1
    if rest <= brake or rest >= len(rows) or rows[-1][0] - rows[rest][0] < 0.5:
        raise ValueError("Missing sustained post-brake rest")
    if max(abs(r[1] - rows[rest][1]) for r in rows[rest:]) > 0.005:
        raise ValueError("Tracker inconsistent with a stationary robot")
    peak = max(r[1] for r in rows[request:])
    if peak <= rows[brake][1] or rows[brake][1] < rows[request][1]:
        raise ValueError("No forward travel or inconsistent marker positions")
    return dict(provenance="user_supplied_unverified", samples=len(rows),
                approach_mps=rows[request][2], request_to_peak_m=peak-rows[request][1],
                brake_to_peak_m=peak-rows[brake][1], request_to_brake_s=rows[brake][0]-rows[request][0],
                request_to_rest_s=rows[rest][0]-rows[request][0])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    path = parser.parse_args().file
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        if next(reader, []) != ["time_s", "position_m", "velocity_mps", "event"]:
            raise ValueError("Expected time_s,position_m,velocity_mps,event")
        rows = [(float(t), float(x), float(v), e) for t, x, v, e in reader]
    print(json.dumps(dict(analyze(rows), input_sha256=hashlib.sha256(path.read_bytes()).hexdigest()),
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
