"""Run one disposable v7 Gazebo world and terminate only its own monitor."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.drive_watchdog import OUTPUT, install
from bridge.guard_v7 import GuardedSupervisor, Link
from scripts.world_v7 import build
from trial_v7 import Driver, wait
from validate_gazebo_safety import process, require


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(stack, record):
    from bridge import sensor_bridge as bridge
    from gz.msgs10.twist_pb2 import Twist

    link = Link()
    stack.callback(link.close)
    driver = Driver(bridge)
    stack.callback(driver.close)
    guard = GuardedSupervisor(link, bridge._get_safety_sample)
    bridge._supervisor = guard
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
    output = driver.commands
    if record["protected"]:
        output = []

        def observe(msg):
            output.append([time.monotonic(), msg.linear.x, msg.angular.z])

        require(driver.node.subscribe(Twist, OUTPUT, observe), "output observer")
        stack.callback(driver.node.unsubscribe, OUTPUT)

    def ready():
        driver.poll()
        state = guard.status()
        return not state["current_risk"] and state["stationary_observed"]

    def drive(duration):
        return bridge.drive(bridge.DriveBody(linear=.12, angular=0, duration=duration))

    try:
        wait(lambda: len(driver.latest) == 6, 45)
        time.sleep(.3)
        guard.stop("startup_requires_operator")
        wait(ready)
        require(output and output[-1][1:] == [0., 0.], "missing startup zero")
        incident = guard.status()["incident_id"]
        require(bridge.safety_ack(incident, token)["status"] == "acknowledged", "ack")
        require(bridge.safety_rearm(incident, token)["status"] == "rearmed", "rearm")
        driver.poll()
        record["control_start"] = time.monotonic()
        control = drive(.35)
        record["control"] = control["status"]
        require(control["status"] == "completed", "nominal control")
        time.sleep(.8)
        wait(ready)
        record["start"] = time.monotonic()
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(drive, 2.)
            wait(lambda: any(t >= record["start"] and v > 0 for t, v, _ in output), 1)
            wait(lambda: driver.odom[-1][0] > record["start"] and driver.odom[-1][2] > .05, 1.25)
            time.sleep(record["delay_ms"] / 1000)
            require(driver.odom[-1][2] > .05 and output[-1][1] > 0 and not future.done(),
                    "not moving at injection")
            record["kill"] = time.monotonic()
            link.worker.kill()
            link.worker.join(1)
            record["exitcode"] = link.worker.exitcode
            result = future.result(timeout=3)
            record.update(status=result["status"], reason=result["reason"],
                          latched=result["safety"]["latched"])
        wait(lambda: driver.odom[-1][0] >= record["kill"] + 2., 5)
    finally:
        record.update(monitor=list(driver.commands), output=list(output), odom=list(driver.odom),
                      events=guard.events())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("delay_ms", type=int, choices=(0, 30, 65))
    parser.add_argument("--protected", action="store_true")
    args = parser.parse_args()
    require(not (ROOT / ".env").exists(), "Use a clean, credential-free snapshot")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_PARTITION="loss_" + secrets.token_hex(16), GZ_IP="127.0.0.1")
    sources = ["bridge/drive_watchdog.py", "bridge/guard_v7.py", "bridge/safety_supervisor.py",
               "bridge/sensor_bridge.py", "scripts/monitor_loss.py", "scripts/trial_v7.py",
               "scripts/world_v7.py", "simulation/models/perseverance/model.sdf",
               "simulation/worlds/mars_terrain.sdf"]
    data = dict(complete=False, protected=args.protected, delay_ms=args.delay_ms,
                sha256={name: digest(ROOT / name) for name in sources})
    with args.output.open("x") as out:
        try:
            with ExitStack() as stack:
                folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
                world = build(folder, 708)
                if args.protected:
                    install(folder)
                data.update(world_sha256=digest(world), model_sha256=digest(folder / "perseverance/model.sdf"))
                os.environ["GZ_SIM_RESOURCE_PATH"] = str(folder)
                os.environ["PYTHONPATH"] = os.pathsep.join(
                    [str(ROOT), *filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))])
                sim = stack.enter_context(process("gz", "sim", "-s", "-r", "--headless-rendering",
                                                  str(world), stdout=subprocess.DEVNULL))
                run(stack, data)
                require(sim.poll() is None, "server exited")
            data["complete"] = True
        finally:
            print(json.dumps(data, allow_nan=False), file=out)


if __name__ == "__main__":
    main()
