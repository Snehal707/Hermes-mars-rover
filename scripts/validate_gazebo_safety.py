"""Run a disposable Gazebo world and exercise the actual ASGI bridge on loopback.

No existing bridge, operator secret, AI service or hardware is required.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
WORLD = "simulation/worlds/mars_terrain.sdf"
MODEL = "simulation/models/perseverance/model.sdf"
sys.path.insert(0, str(ROOT))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def process(*command, stdout):
    child = subprocess.Popen(command, stdout=stdout, start_new_session=True)
    try:
        yield child
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


def world_service(action, request_type, payload):
    result = subprocess.check_output([
        "gz", "service", "-s", f"/world/mars_surface/{action}",
        "--reqtype", f"gz.msgs.{request_type}", "--reptype", "gz.msgs.Boolean",
        "--timeout", "5000", "--req", payload,
    ], text=True, timeout=8)
    require("data: true" in result, f"Gazebo {action} failed")


def exercise(client, bridge, token, sim, observer, trace, report):
    from bridge.safety_supervisor import parse_odom_speed

    def wait_for(predicate, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            require(sim.poll() is None and observer.poll() is None, "Gazebo process exited")
            state = client.get("/safety").raise_for_status().json()
            if predicate(state):
                return state
            time.sleep(0.1)
        raise RuntimeError(f"Condition timed out: {state}")

    def record(name, **data):
        report["checks"].append({"check": name, **data})
        print(name, flush=True)

    def stationary():
        state = wait_for(lambda s: s["stationary_observed"] and
                         all(s["sensor_health"].values()) and s["current_risk"] is None)
        sample = bridge._get_safety_sample()
        return dict(state, speed_mps=sample.odom_linear_mps, yaw_rate_rad_s=sample.odom_angular_rad_s)

    def rearm(name):
        before = stationary()
        require(before["latched"], "Latch unexpectedly released")
        options = {"params": {"incident": before["incident_id"]}, "headers": {"X-Safety-Operator-Token": token}}
        ack = client.post("/safety/ack", **options).raise_for_status().json()
        require(ack["status"] == "acknowledged" and ack["safety"]["latched"], "ack released motion")
        response = client.post("/safety/rearm", **options)
        data = response.raise_for_status().json()
        require(data["status"] == "rearmed" and data["safety"]["ready"], "Rearm failed")
        record(name, before=before, status=data["status"])

    def move(duration):
        return client.post("/safety/move", json={
            "linear": 0.15, "angular": 0, "duration": duration, "source": "gazebo_validation",
        }).raise_for_status().json()

    def deny(name, reason):
        response = move(1)
        events = bridge._supervisor.events()
        attempts = [e for e in events if e["request_id"] == response["request_id"]
                    and e["event"] == "publish_attempt"]
        require(response["status"] == "hazard_stop" and response["reason"] == reason
                and response["safety"]["latched"] and len(attempts) == 3
                and all(e["linear"] == e["angular"] == 0 for e in attempts), name)
        record(name, response=response, nonzero_attempts=0)

    def topic_commands():
        # gz topic prints a blank line after each Twist, omitting zero fields.
        frames = trace.read_text().strip().split("\n\n")
        speeds = [parse_odom_speed("twist {" + f + "}") for f in frames]
        require(all(s is not None for s in speeds), "Malformed or missing command trace")
        return speeds

    wait_for(lambda s: all(s["sensor_health"].values()), 60)
    deny("startup_latch", "startup_requires_operator")
    rearm("startup_rearm")

    # A rendered target in the scan plane, without contact forces on the rover.
    target = """<sdf version='1.9'><model name='safety_target'><static>true</static>
    <pose>1.05 0 2.1 0 0 0</pose><link name='target'><visual name='surface'>
    <geometry><box><size>0.2 0.5 2</size></box></geometry></visual></link></model></sdf>"""
    world_service("create", "EntityFactory", "sdf: " + json.dumps(target))
    wait_for(lambda s: s["reason"] == "obstacle_inside_clearance")
    deny("external_target", "obstacle_inside_clearance")
    world_service("remove", "Entity", 'name: "safety_target", type: MODEL')
    stationary()
    deny("retained_after_clear", "obstacle_inside_clearance")
    rearm("clear_path_rearm")

    for sensor in ("imu", "lidar", "depth", "lower", "navcam"):
        # Disconnect just this subscription, leaving the simulator running.
        with patch.object(bridge, sensor.upper() + "_TOPIC", "/validation/disconnected"):
            def isolated_fault(state):
                return all(ok == (name != sensor) for name, ok in state["sensor_health"].items())

            wait_for(isolated_fault)
            deny(sensor + "_disconnected", sensor + "_unavailable_or_stale")
            options = {"params": {"incident": bridge._supervisor.status()["incident_id"]},
                       "headers": {"X-Safety-Operator-Token": token}}
            # An absent subscription can make other readings expire while sending
            # three zeros. Keep the fault active and isolate it again for rearm.
            wait_for(lambda s: isolated_fault(s) and s["stationary_observed"])
            client.post("/safety/ack", **options).raise_for_status()
            result = client.post("/safety/rearm", **options)
            require(result.json()["reason"] == sensor + "_unavailable_or_stale", "wrong fault")
            require(result.json()["status"] == "blocked", "Rearmed with missing sensor")
            record(sensor + "_rearm_blocked", reason=result.json()["reason"])
        rearm(sensor + "_restored_rearm")

    commands = topic_commands()
    require(len(commands) == 27 and not any(x or z for x, z in commands), "Unsafe topic trace")
    record("pre_motion_topic", observed_zeros=len(commands), observed_nonzero=0)
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(move, 8)
        wait_for(lambda s: s["motion_active"] and
                 (bridge._get_safety_sample().odom_linear_mps or 0) > 0.05)
        moving = bridge._get_safety_sample().odom_linear_mps
        stop = client.post("/safety/stop").raise_for_status().json()
        interrupted = active.result(timeout=10)
    require(stop["status"] == "stopped" and interrupted["status"] == "hazard_stop"
            and interrupted["safety"]["latched"], "Emergency stop failed")
    events = bridge._supervisor.events()
    stop_seq = next(e["sequence"] for e in events if e["event"] == "stop_requested"
                    and e["request_id"] == stop["request_id"])
    require(not any(e["sequence"] > stop_seq and e["event"] == "publish_attempt"
                    and (e["linear"] or e["angular"]) for e in events), "Motion after stop")
    record("emergency_stop", moving_mps=moving, stop=stop, interrupted=interrupted, after=stationary())
    code = client.post("/safety/rearm", headers={"X-Safety-Operator-Token": "invalid"}).status_code
    require(code == 403, "Invalid credential accepted")
    record("invalid_credential", http_status=code)
    deny("retained_after_stop", "operator_stop")
    rearm("authorized_rearm")

    start = bridge.get_state()["position"]["x"]
    count = len(topic_commands())
    nominal = move(2)
    after = stationary()
    end = bridge.get_state()["position"]["x"]
    commands = topic_commands()
    require(nominal["status"] == "completed" and end > start + 0.001
            and any(x > 0 for x, _ in commands[count:]) and commands[-3:] == [(0, 0)] * 3,
            "Nominal motion or final zero burst not observed")
    record("nominal", response=nominal, start_odom_x_m=start, end_odom_x_m=end, after=after)
    expected = [(abs(e["linear"]), abs(e["angular"])) for e in bridge._supervisor.events()
                if e["event"] == "publish_ok"]
    require(commands == expected, "Command subscriber disagrees with bridge audit")
    report["topic_speed_magnitudes_mps_rad_s"] = commands


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output = args.output.absolute()
    os.chdir(ROOT)
    os.environ.update(GZ_PARTITION="hermes_" + secrets.token_hex(16), GZ_IP="127.0.0.1",
                      GZ_SIM_RESOURCE_PATH=str(ROOT / "simulation/models"),
                      HERMES_GZ_WORLD_NAME="mars_surface")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    from bridge import sensor_bridge as bridge

    report = {
        "environment": "gazebo", "passed": False, "checks": [],
        "python": platform.python_version(),
        "renderer": "software requested" if os.getenv("LIBGL_ALWAYS_SOFTWARE") else "default",
        "topic_scope": "startup through nominal completion, before bridge shutdown",
        "poll_interval_s": bridge.POLL_INTERVAL, "topic_timeout_s": bridge.TOPIC_TIMEOUT_SEC,
        "gazebo": subprocess.check_output(["gz", "sim", "--versions"], text=True).strip(),
        "sha256": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in (
            WORLD, MODEL, "bridge/sensor_bridge.py", "bridge/safety_supervisor.py",
            "scripts/validate_gazebo_safety.py")},
    }
    try:
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "twist.txt"
            with (process("gz", "sim", "-s", "-r", "--headless-rendering", WORLD,
                          stdout=subprocess.DEVNULL) as sim,
                  trace.open("w") as dest,
                  process("gz", "topic", "-e", "-t", bridge.CMD_VEL_TOPIC, stdout=dest) as observer,
                  TestClient(bridge.app) as client):
                token = secrets.token_urlsafe(32)
                os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
                exercise(client, bridge, token, sim, observer, trace, report)
        require(bridge._supervisor.status()["zero_command_published"], "Shutdown zero failed")
        report["passed"] = True
    finally:
        report["events"] = bridge._supervisor.events()
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
