"""One isolated, instrumented perception test. Never modify the live gate thresholds."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import hashlib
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
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.drive_watchdog import OUTPUT, install
from bridge.guard_v7 import Link
from bridge.witness_v8 import Witness, WitnessedSupervisor
from scripts.world_v7 import build
from trial_v7 import Driver, wait
from validate_gazebo_safety import process, require


def run(stack, data):
    from bridge import sensor_bridge as b
    from gz.msgs10.twist_pb2 import Twist
    link = Link()
    stack.callback(link.close)
    witness = Witness(b.LIDAR_TOPIC)
    stack.callback(witness.close)
    driver = Driver(b)
    stack.callback(driver.close)
    output = []

    def observe(msg):
        output.append([time.monotonic(), msg.linear.x, msg.angular.z])

    require(driver.node.subscribe(Twist, OUTPUT, observe), "drive observer")
    stack.callback(driver.node.unsubscribe, OUTPUT)
    gate = b._supervisor = WitnessedSupervisor(link, b._get_safety_sample, witness)
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)

    def ready():
        driver.poll()
        status = gate.status()
        return status["stationary_observed"] and not status["current_risk"]

    def recover():
        driver.place(4, 0)
        wait(ready)
        incident = gate.status()["incident_id"]
        require(b.safety_ack(incident, token)["status"] == "acknowledged", "ack")
        require(b.safety_rearm(incident, token)["status"] == "rearmed", "rearm")

    def request(name, x, y, replace=None):
        driver.place(x, y)
        driver.snapshot()
        driver.snapshot()
        fresh = driver.poll(replace)
        row = dict(mode=name, x=x, y=y, sample=asdict(b._get_safety_sample()),
                   mast=min(fresh[b.LIDAR_TOPIC][1].ranges), begin=len(output))
        result = b.drive(b.DriveBody(linear=.04, angular=0., duration=.04))
        time.sleep(.15)
        row.update(status=result["status"], reason=result["reason"], request=result["request_id"],
                   end=len(output))
        data["cases"].append(row)
        print(name, result["status"], result["reason"], row["sample"]["obscured_columns"], flush=True)

    try:
        wait(lambda: len(driver.latest) == 6, 45)
        time.sleep(.35)
        gate.stop("startup_requires_operator")
        recover()
        request("clear", 3.5, 0)
        require(data["cases"][-1]["status"] == "completed", "clear control")
        mode = data["mode"]
        if mode in ("original", "level", "raised"):
            for seed in range(820, 830):
                rng = random.Random(seed)
                for _ in range(4):
                    rng.random()
                request(f"near-{seed}", .3 + rng.uniform(1.25, 1.45), 0.)
                if gate.status()["latched"]:
                    recover()
            for i in range(5):
                request(f"close-{i}", .3 + .55 + i * .1, 0.)
                if gate.status()["latched"]:
                    recover()
        else:
            for seed in (851, 852):
                rng = random.Random(seed)
                distance, angle = rng.uniform(.51, .82), rng.uniform(-.38, .38)
                driver.place(4, 0)
                driver.snapshot()
                held = driver.snapshot()
                channels = (b.LIDAR_TOPIC, b.LOWER_TOPIC, b.NAVCAM_TOPIC, b.DEPTH_TOPIC)
                replace = {t: held[t] for t in channels} if mode == "substitute" else None
                request(f"{mode}-{seed}", .3 + distance * math.cos(angle),
                        distance * math.sin(angle), replace)
                if gate.status()["latched"]:
                    recover()
    finally:
        data.update(events=gate.events(), raw=driver.commands, output=output,
                    monitor=link.call("events")["events"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("mode", choices=("original", "level", "raised", "substitute", "hidden"))
    args = parser.parse_args()
    require(not (ROOT / ".env").exists(), "clean copy required")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_IP="127.0.0.1", GZ_PARTITION="p_" + secrets.token_hex(16))
    os.environ["PYTHONPATH"] = os.pathsep.join(
        [str(ROOT), *filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))])
    sources = ["bridge/witness_v8.py", "scripts/perception_v8.py", "scripts/world_v7.py",
               "scripts/trial_v7.py", "bridge/guard_v7.py", "bridge/drive_watchdog.py",
               "bridge/sensor_bridge.py", "bridge/safety_supervisor.py",
               "simulation/models/perseverance/model.sdf", "simulation/worlds/mars_terrain.sdf"]
    data = dict(mode=args.mode, complete=False, cases=[], environment="Gazebo",
                sha256={n: hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in sources})
    with args.output.open("x") as out:
        try:
            with ExitStack() as stack:
                folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
                world = build(folder, 708, "blind" if args.mode in ("substitute", "hidden") else "none")
                install(folder)
                model = folder / "perseverance/model.sdf"
                if args.mode in ("level", "raised"):
                    tree = ET.parse(model)
                    tree.find(".//sensor[@name='navcam_left']/pose").text = (
                        "0.5 0.15 1.64 0 0 0" if args.mode == "raised" else "0.5 0.15 1.5 0 0 0")
                    tree.write(model)
                if args.mode == "hidden":
                    tree = ET.parse(world)
                    tree.find(".//model[@name='test_fixture']//visibility_flags").text = "0"
                    tree.write(world)
                data.update(world_sha256=hashlib.sha256(world.read_bytes()).hexdigest(),
                            model_sha256=hashlib.sha256(model.read_bytes()).hexdigest())
                os.environ["GZ_SIM_RESOURCE_PATH"] = str(folder)
                sim = stack.enter_context(process("gz", "sim", "-s", "-r", "--headless-rendering",
                                                  str(world), stdout=subprocess.DEVNULL))
                run(stack, data)
                require(sim.poll() is None, "server exited")
            data["complete"] = True
        finally:
            print(json.dumps(data, allow_nan=False), file=out)


if __name__ == "__main__":
    main()
