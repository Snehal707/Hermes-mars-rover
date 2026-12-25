"""Offline DJI RoboMaster EP Core interface experiment. All data synthetic.

Never imports the device SDK, opens a socket or writes to a robot.
"""
from dataclasses import asdict, dataclass, replace
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge.safety_supervisor import SafetySample, SafetySupervisor


@dataclass(frozen=True)
class Frame:
    # Hypothetical four fitted ToF modules. Timestamps are host receipt times.
    tof_mm: tuple[int, ...]
    tof_at: float
    extra_depth_m: float | None
    depth_at: float
    tilt_rad: float
    linear_speed: float
    yaw_deg_s: float
    state_at: float
    lower_m: float | None = None
    lower_at: float | None = None


def adapt(frame: Frame) -> SafetySample:
    # Require every configured channel. The synthetic acceptance window is a
    # project assumption; it is not a manufacturer safety specification.
    valid = len(frame.tof_mm) == 4 and all(type(v) is int and 0 < v <= 3000 for v in frame.tof_mm)
    return SafetySample(
        imu_tilt_rad=frame.tilt_rad, imu_at=frame.state_at,
        lidar_min_m=min(frame.tof_mm) / 1000 if valid else None,
        lidar_at=frame.tof_at if valid else None,
        odom_linear_mps=abs(frame.linear_speed),
        odom_angular_rad_s=abs(math.radians(frame.yaw_deg_s)), odom_at=frame.state_at,
        # Synthetic clear optical control. No device video is loaded here.
        obscured_columns=0, navcam_at=frame.state_at,
        lower_min_m=frame.lower_m, lower_at=frame.lower_at,
        depth_min_m=frame.extra_depth_m, depth_at=frame.depth_at,
    )


def trial(name, fault, expected):
    calls = []
    now = [100.0]

    def read():
        t = now[0]
        return Frame((1600, 1700, 1800, 1800), t, 1.5, t, 0.01, 0, 0, t, 2.0, t)

    def capture(x, yaw):
        calls.append(dict(x=x, y=0, z=math.degrees(yaw), timeout=0.25))

    def sleep(dt):
        now[0] += dt

    current = {}
    gate = SafetySupervisor(capture, lambda: adapt(replace(read(), **current)),
                            clock=lambda: now[0], sleep=sleep, start_latched=True,
                            environment="synthetic_ep_core")
    gate.stop("startup_requires_operator")
    incident = gate.status()["incident_id"]
    gate.acknowledge(incident)
    if gate.rearm(incident)["status"] != "rearmed":
        raise RuntimeError("synthetic startup failed")
    current.update(fault)
    frame = asdict(replace(read(), **current))
    outcome = gate.move(0.12, 0.0, 0.15, source="offline_ep_core")
    nonzero = sum(bool(c["x"] or c["y"] or c["z"]) for c in calls)
    passed = (outcome["reason"] == expected and
              outcome["status"] == ("hazard_stop" if expected else "completed") and
              (nonzero == 0 if expected else nonzero > 0))
    return dict(case=name, input=frame, expected_reason=expected, passed=passed,
                simulated_drive_speed_calls=calls, outcome=outcome, nonzero=nonzero)


def main():
    cases = [
        ("close_tof", {"tof_mm": (1600, 1700, 500, 1800)}, "obstacle_inside_clearance"),
        ("false_clear_tof", {"extra_depth_m": 0.45}, "depth_inside_clearance"),
        ("missing_channel", {"tof_mm": (1600, 1600, 1600)}, "lidar_unavailable_or_stale"),
        ("invalid_tof", {"tof_mm": (1600, 0, 1600, 1600)}, "lidar_unavailable_or_stale"),
        ("old_tof", {"tof_at": 94}, "lidar_unavailable_or_stale"),
        ("missing_extra_sensor", {"extra_depth_m": None}, "depth_unavailable_or_stale"),
        ("missing_lower", {"lower_m": None}, "lower_unavailable_or_stale"),
        ("dual_false_clear", {"lower_m": 0.52}, "lower_inside_clearance"),
        ("clear", {}, None),
    ]
    results = [trial(*case) for case in cases]
    print(json.dumps(dict(environment="synthetic_ep_core", device_recording=False,
                          connected=False, cases=results), indent=2, allow_nan=False))
    return int(not all(r["passed"] for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
