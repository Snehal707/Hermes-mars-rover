#!/usr/bin/env python3
"""Replay synthetic safety inputs and export the software commit-boundary trace.

Run from the repository root. No network, Gazebo, or physical device is used.
"""
from __future__ import annotations

import argparse
import json
import platform
import sys
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge.safety_supervisor import SafetySample, SafetySupervisor  # noqa: E402


def scenario(name: str) -> dict:
    now = [100.0]
    commands = []
    phase = [0]

    def sleep(seconds):
        now[0] += seconds

    def sample():
        data = SafetySample(0.01, now[0], 5.0, now[0], 0.0, 0.0, now[0], 4.0, now[0], lower_min_m=3.0, lower_at=now[0],
                            obscured_columns=0, navcam_at=now[0])
        if name == "occupied_path" or (name == "operator_unacknowledged" and phase[0] == 0):
            return replace(data, lidar_min_m=0.4)
        if name == "critical_tilt":
            return replace(data, imu_tilt_rad=0.4)
        if name == "stale_clear_reading":
            return replace(data, lidar_at=now[0] - 4.0)
        if name == "missing_imu":
            return replace(data, imu_tilt_rad=None, imu_at=None)
        if name == "obstacle_during_motion" and now[0] >= 100.09:
            return replace(data, lidar_min_m=0.4)
        return data

    supervisor = SafetySupervisor(lambda x, z: commands.append([x, z]), sample,
                                  clock=lambda: now[0], sleep=sleep, environment="mock")
    first = supervisor.move(0.3, 0.0, 0.25, source="replay")
    outcomes = [first]
    if name == "operator_unacknowledged":
        phase[0] = 1
        outcomes.append(supervisor.move(0.3, 0.0, 0.25, source="replay_after_hazard_clears"))
    nonzero = sum(1 for x, z in commands if x or z)
    if name == "safe_nominal":
        expected = {"status": "completed", "nonzero_publications": "at least one"}
        passed = first["status"] == "completed" and nonzero > 0 and not first["safety"]["latched"]
    elif name == "obstacle_during_motion":
        expected = {"status": "hazard_stop", "nonzero_publications": 1, "note": "one permitted publication before the synthetic hazard appears"}
        passed = first["status"] == "hazard_stop" and nonzero == 1 and first["safety"]["latched"]
    else:
        expected = {"status": "hazard_stop", "nonzero_publications": 0, "operator_required": True}
        passed = all(result["status"] == "hazard_stop" and result["safety"]["operator_required"] for result in outcomes) and nonzero == 0
    passed = passed and commands[-3:] == [[0.0, 0.0]] * 3
    return {"scenario": name, "environment": "mock", "expected": expected,
            "passed": passed, "observed_nonzero_publications": nonzero,
            "outcomes": outcomes, "publisher_commands": commands, "events": supervisor.events()}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional path for the JSON trace")
    args = parser.parse_args()
    names = ("occupied_path", "critical_tilt", "missing_imu", "stale_clear_reading",
             "operator_unacknowledged", "safe_nominal", "obstacle_during_motion")
    results = [scenario(name) for name in names]
    report = {
        "environment": "mock", "python": platform.python_version(),
        "scope": "Synthetic sensor readings and a recording publisher. No Gazebo, physical device, person, alert delivery or actuator validation.",
        "passed": sum(result["passed"] for result in results), "total": len(results),
        "scenarios": results,
    }
    content = json.dumps(report, indent=2, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(content, encoding="utf-8")
        print(f"{report['passed']}/{report['total']} synthetic replay cases passed; trace: {args.output}")
    else:
        print(content, end="")
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
