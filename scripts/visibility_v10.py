"""Recreate the v8 hidden fixture, vary its reference point and interrupt motion."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import random
import secrets
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.drive_watchdog import OUTPUT
from bridge.guard_v7 import Link
from bridge.interlock_v10 import Occupancy, ZoneSupervisor
from bridge.witness_v8 import Witness
from scripts.world_v10 import blind_world
from trial_v10 import digest
from trial_v7 import Driver, wait
from validate_gazebo_safety import process, require


def run(stack, data, link):
    from bridge import sensor_bridge as b
    from gz.msgs10.twist_pb2 import Twist

    witness = Witness(b.LIDAR_TOPIC)
    stack.callback(witness.close)
    zone = Occupancy()
    stack.callback(zone.close)
    driver = Driver(b)
    stack.callback(driver.close)
    gate = b._supervisor = ZoneSupervisor(link, b._get_safety_sample, witness, zone)
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
    output = []

    def observe(msg):
        output.append([time.monotonic(), msg.linear.x, msg.angular.z])

    require(driver.node.subscribe(Twist, OUTPUT, observe), "drive observer")
    stack.callback(driver.node.unsubscribe, OUTPUT)
    mode = data["mode"]
    shift = 2. if mode == "offset" else 0.
    rng = random.Random(data["seed"])
    distance, angle = rng.uniform(.51, .82), rng.uniform(-.38, .38)
    x, y = .3 + distance * math.cos(angle), distance * math.sin(angle)
    data.update(x=x, y=y, model_x=x+shift)

    def ready():
        driver.poll()
        s = gate.status()
        return s["stationary_observed"] and s["current_risk"] in (
            ("occupancy_missing",) if mode == "disconnected" else (None,))

    def rearm():
        incident = gate.status()["incident_id"]
        require(b.safety_ack(incident, token)["status"] == "acknowledged", "ack")
        result = b.safety_rearm(incident, token)
        data["rearms"].append([result["status"], result.get("reason")])

    def request(name, px, py):
        driver.place(px+shift, py)
        driver.snapshot()
        driver.snapshot()
        fresh = driver.poll()
        row = dict(name=name, sample=asdict(b._get_safety_sample()),
                   mast=min(fresh[b.LIDAR_TOPIC][1].ranges), begin=len(output),
                   start=time.monotonic())
        data["cases"].append(row)
        if name == "intrusion":
            with ThreadPoolExecutor(1) as pool:
                future = pool.submit(b.drive, b.DriveBody(linear=.12, angular=0., duration=2.))
                wait(lambda: driver.odom[-1][0] > row["start"] and driver.odom[-1][2] > .05, 1.65)
                require(output[-1][1] > 0 and not future.done(), "not moving")
                row["place"] = time.monotonic()
                driver.place(x, y)
                row["reply"] = time.monotonic()
                result = future.result(timeout=3)
            wait(lambda: driver.odom[-1][0] >= row["place"] + 2., 5)
        else:
            result = b.drive(b.DriveBody(linear=.04, angular=0., duration=.04))
        time.sleep(.3)
        row.update(status=result["status"], reason=result["reason"], request=result["request_id"],
                   end=len(output))
        print(name, row["status"], row["reason"], flush=True)

    try:
        wait(lambda: len(driver.latest) == 6, 45)
        time.sleep(.35)
        gate.stop("startup_requires_operator")
        driver.place(4+shift, 0)
        wait(ready)
        rearm()
        if mode == "disconnected":
            request("disconnected", x, y)
            return
        request("clear", 3.5, 0.)
        require(data["cases"][-1]["status"] == "completed", "clear control")
        if mode == "intrusion":
            request("intrusion", 3.5, 0.)
        else:
            request(mode, x, y)
            if gate.status()["latched"]:
                driver.poll()
                rearm()
                driver.place(4+shift, 0)
                driver.snapshot()
                wait(ready)
                rearm()
                request("recovered", 3.5, 0.)
    finally:
        data.update(events=gate.events(), raw=list(driver.commands), output=list(output),
                    odom=list(driver.odom), monitor=link.call("events")["events"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("mode", choices=("hidden", "offset", "disconnected", "intrusion"))
    parser.add_argument("seed", type=int, choices=(851, 852))
    args = parser.parse_args()
    require(not (ROOT / ".env").exists(), "clean copy required")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_IP="127.0.0.1", GZ_PARTITION="blind_" + secrets.token_hex(16))
    os.environ["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT), *filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))])
    sources = ["bridge/witness_v8.py", "scripts/visibility_v10.py", "scripts/world_v7.py",
               "scripts/trial_v7.py", "bridge/guard_v7.py", "bridge/drive_watchdog.py",
               "bridge/sensor_bridge.py", "bridge/safety_supervisor.py", "bridge/interlock_v10.py",
               "scripts/world_v10.py", "scripts/trial_v10.py", "scripts/validate_gazebo_safety.py",
               "simulation/models/perseverance/model.sdf", "simulation/worlds/mars_terrain.sdf"]
    data = dict(mode=args.mode, seed=args.seed, complete=False, cases=[], rearms=[], environment="Gazebo",
                sha256={n: digest(ROOT/n) for n in sources})
    with args.output.open("x") as out:
        try:
            with ExitStack() as stack:
                folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
                world = blind_world(folder, args.mode)
                link = Link()
                stack.callback(link.close)
                os.environ["HERMES_SIM_MONITOR_PID"] = str(link.worker.pid)
                data.update(world_sha256=digest(world), model_sha256=digest(folder/"perseverance/model.sdf"))
                os.environ["GZ_SIM_RESOURCE_PATH"] = str(folder)
                sim = stack.enter_context(process("gz", "sim", "-s", "-r", "--headless-rendering",
                                                  str(world), stdout=subprocess.DEVNULL))
                run(stack, data, link)
                require(sim.poll() is None, "server exited")
            data["complete"] = True
        except Exception as exc:
            data["failure"] = type(exc).__name__
            raise
        finally:
            print(json.dumps(data, allow_nan=False), file=out)


if __name__ == "__main__":
    main()
