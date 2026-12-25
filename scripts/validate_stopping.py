"""Measure simulated planar travel from a software stop using independent model pose."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import subprocess
import threading
import time

from fastapi.testclient import TestClient
from validate_gazebo_safety import MODEL, ROOT, WORLD, process, require


def observe(stack, topic, project):
    """Keep simulation time and host receipt time in separate fields."""
    proc = stack.enter_context(process("gz", "topic", "-e", "-t", topic, "--json-output",
                                       stdout=subprocess.PIPE))
    rows = []

    def collect():
        for line in proc.stdout:
            if line.strip():
                arrival = time.monotonic()
                data = json.loads(line)
                row = project(data)
                if row is not None:
                    rows.append(dict(host_s=arrival, **row))

    threading.Thread(target=collect, daemon=True).start()
    return rows


def pose(data):
    t = data["header"]["stamp"]
    pos = next(item["position"] for item in data["pose"] if item.get("name") == "perseverance")
    return dict(sim_s=int(t.get("sec", 0)) + t.get("nsec", 0) / 1e9,
                x=pos.get("x", 0), y=pos.get("y", 0))


def distance(a, b):
    return math.hypot(b["x"] - a["x"], b["y"] - a["y"])


def velocity(a, b):
    return distance(a, b) / (b["sim_s"] - a["sim_s"])


def metrics(rows, request_s, zero_s):
    """Report path length from the last pose received before each host marker."""
    require(all(a["host_s"] < b["host_s"] and a["sim_s"] < b["sim_s"]
                for a, b in zip(rows, rows[1:])), "clock order")
    first, zero = [max(i for i, r in enumerate(rows) if r["host_s"] <= t)
                   for t in (request_s, zero_s)]
    require(0 < first <= zero < len(rows) - 1 and request_s <= zero_s, "missing bracket")
    moving = velocity(rows[first - 1], rows[first])
    require(moving > 0.05, "model not moving at request")
    # First sample after the last interval above 0.01 m/s, with sustained confirmation.
    last = max(i for i in range(first, len(rows)) if velocity(rows[i-1], rows[i]) > 0.01)
    require(rows[-1]["sim_s"] - rows[last]["sim_s"] >= 0.30, "no sustained stop")
    gap = max(b["sim_s"] - a["sim_s"] for a, b in zip(rows[first:], rows[first+1:]))
    require(gap < 0.15, "insufficient pose sampling")

    def travel(start):
        return sum(distance(rows[i-1], rows[i]) for i in range(start+1, last+1))

    return dict(request_index=first, zero_index=zero, stopped_index=last,
                approach_mps=moving, request_to_rest_m=travel(first), zero_to_rest_m=travel(zero),
                request_pose_age_host_s=request_s - rows[first]["host_s"],
                zero_pose_age_host_s=zero_s - rows[zero]["host_s"], max_gap_sim_s=gap,
                elapsed_sim_s=rows[last]["sim_s"] - rows[first]["sim_s"])


def wait(condition, timeout=25):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return
        time.sleep(0.025)
    raise RuntimeError("timed out waiting for simulation state")


def exercise(stack, b, data):
    stack.enter_context(process("gz", "sim", "-s", "-r", "--headless-rendering", WORLD,
                                stdout=subprocess.DEVNULL))
    poses = observe(stack, "/world/mars_surface/dynamic_pose/info", pose)
    commands = observe(stack, b.CMD_VEL_TOPIC, lambda m: dict(
        linear=m["linear"].get("x", 0), angular=m["angular"].get("z", 0)))
    client = stack.enter_context(TestClient(b.app))
    token = secrets.token_urlsafe(32)
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token

    def safe():
        s = b.safety_status()
        return s["stationary_observed"] and s["current_risk"] is None

    wait(lambda: len(poses) > 3 and len(commands) >= 3 and safe(), 60)
    for speed in (0.10, 0.15, 0.25):
        incident = b.safety_status()["incident_id"]
        require(b.safety_ack(incident, token)["status"] == "acknowledged", "ack failed")
        require(b.safety_rearm(incident, token)["status"] == "rearmed", "rearm failed")
        start, before = len(poses), len(commands)
        with ThreadPoolExecutor(max_workers=1) as pool:
            active = pool.submit(client.post, "/safety/move",
                                 json=dict(linear=speed, angular=0, duration=12))
            try:
                wait(lambda: active.done() or (len(poses) > start + 5 and
                     min(velocity(poses[i-1], poses[i]) for i in (-3, -2, -1)) >= speed * 0.85), 10)
                require(not active.done(), "drive ended before stop")
            finally:
                requested = time.monotonic()
                stop = client.post("/safety/stop").raise_for_status().json()
            result = active.result().raise_for_status().json()
        require(stop["status"] == "stopped" and result["status"] == "hazard_stop", "stop failed")
        wait(lambda: safe() and poses[-1]["sim_s"] - poses[start]["sim_s"] > 1.5)
        at = poses[-1]["sim_s"]
        wait(lambda: poses[-1]["sim_s"] > at + 0.45)
        observed = commands[before:]
        zero = next(c for c in observed if c["host_s"] >= requested and not c["linear"])
        require(all(not (c["linear"] or c["angular"]) for c in observed if c["host_s"] >= zero["host_s"]),
                "motion after observed zero")
        selected = poses[start:]
        run = dict(requested_mps=speed, stop_request_host_s=requested, first_zero_host_s=zero["host_s"],
                   drive_id=result["request_id"], stop_id=stop["request_id"], poses=selected, commands=observed)
        data["trials"].append(run)
        run["metrics"] = metrics(selected, requested, zero["host_s"])
        print(speed, run["metrics"], flush=True)
    data["topic"] = commands.copy()
    require([[c["linear"], c["angular"]] for c in data["topic"]] ==
            [[e["linear"], e["angular"]] for e in b._supervisor.events() if e["event"] == "publish_ok"],
            "observer divergence")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.chdir(ROOT)
    os.environ.update(GZ_PARTITION="distance_" + secrets.token_hex(16), GZ_IP="127.0.0.1",
                      GZ_SIM_RESOURCE_PATH=str(ROOT / "simulation/models"))
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    from bridge import sensor_bridge as b
    files = [WORLD, MODEL, "bridge/sensor_bridge.py", "bridge/safety_supervisor.py",
             "scripts/validate_gazebo_safety.py", "scripts/validate_stopping.py"]
    data = dict(environment="gazebo_model_pose", passed=False, trials=[],
                sha256={f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files})
    try:
        with ExitStack() as stack:
            exercise(stack, b, data)
        data["passed"] = True
    finally:
        data["events"] = b._supervisor.events()
        args.output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
