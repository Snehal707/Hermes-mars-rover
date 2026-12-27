"""Stationary target study. No pose service calls during the approach."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.confirmed_v11 import Feedback, MeasuredSupervisor
from bridge.drive_watchdog import OUTPUT
from bridge.geometry_v11 import HULLS, required
from bridge.guard_v7 import Link
from bridge.interlock_v10 import Occupancy
from bridge.witness_v8 import Witness
from scripts.world_v11 import generate

SOURCES = ["bridge/"+name+".py" for name in ("geometry_v11", "confirmed_v11", "server_v11",
           "interlock_v10", "guard_v7", "drive_watchdog", "sensor_bridge", "safety_supervisor", "witness_v8")]
SOURCES += ["scripts/"+name+".py" for name in ("trial_v7", "stopping_v11", "world_v7", "world_v8",
            "world_v10", "world_v11", "validate_gazebo_safety", "runtime_v11")]
SOURCES += ["simulation/models/perseverance/model.sdf", "simulation/worlds/mars_terrain.sdf"]


def conditions():
    for profile in HULLS:
        for speed in (.06, .10, .15):
            for brake in (.25, .5):
                # Acceleration cap 0.5 m/s². Allow acceleration plus 6 mm of cruise.
                gap = required(speed, brake) + speed**2 + .006
                name = f"{profile}-{round(speed*100)}-{round(brake*100)}"
                yield name, dict(profile=profile, speed=speed, brake=brake, initial=gap, mode="fixed")
        yield profile+"-reserve", dict(profile=profile, speed=.03, brake=.25, initial=1.02, mode="reserve")


def world(folder, d):
    path = generate(folder, d["profile"], d["brake"])
    tree = ET.parse(path)
    x = HULLS[d["profile"]][0] + .09 + d["initial"] + 2.
    z = .07 if d["profile"] == "vacuum" else 1.225
    tree.find(".//model[@name='test_fixture']/pose").text = f"{x} 0 {z} 0 0 0"
    tree.write(path)
    return path


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def exercise(stack, d, link):
    from bridge import sensor_bridge as b
    from gz.msgs10.twist_pb2 import Twist
    from trial_v7 import Driver, wait

    driver = Driver(b)
    stack.callback(driver.close)
    witness = Witness(b.LIDAR_TOPIC)
    stack.callback(witness.close)
    zone = Occupancy()
    stack.callback(zone.close)
    observer = Feedback()
    stack.callback(observer.close)
    feedback = Feedback()
    stack.callback(feedback.close)
    gate = b._supervisor = MeasuredSupervisor(link, b._get_safety_sample, witness, zone, feedback, d["brake"])
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
    output = []

    def receive(msg):
        output.append([time.monotonic(), msg.linear.x, msg.angular.z])

    if not driver.node.subscribe(Twist, OUTPUT, receive):
        raise RuntimeError("observer unavailable")
    stack.callback(driver.node.unsubscribe, OUTPUT)

    def ready():
        driver.poll()
        s = gate.status()
        return s["stationary_observed"] and not s["current_risk"]

    def recover():
        wait(ready, 12)
        incident = gate.status()["incident_id"]
        if (b.safety_ack(incident, token)["status"] != "acknowledged" or
                b.safety_rearm(incident, token)["status"] != "rearmed"):
            raise RuntimeError("startup or recovery blocked")

    def request(name, speed):
        driver.poll()
        c = dict(name=name, speed=speed, begin=time.monotonic(), sample=asdict(b._get_safety_sample()))
        d["cases"].append(c)
        result = b.drive(b.DriveBody(linear=speed, angular=0., duration=2.))
        if name != "fast":
            wait(lambda: observer.read() and observer.read()["phase"] == "rest", 6.)
        time.sleep(.35)
        c.update(status=result["status"], reason=result["reason"], latched=result["safety"]["latched"],
                 request=result["request_id"], end=time.monotonic())
        print(name, c["status"], c["reason"], flush=True)

    try:
        wait(lambda: len(driver.latest) == 6 and feedback.read() and feedback.read()["sim"] >= .9, 35)
        gate.stop("startup_requires_operator")
        recover()
        if d["mode"] == "reserve":
            request("fast", .15)
            if not d["cases"][-1]["latched"] or any(v for _, v, _ in output):
                raise RuntimeError("unsafe start")
            recover()
        request("fixed", d["speed"])
    finally:
        with observer.lock:
            samples = list(observer.rows)
        d.update(events=gate.events(), output=list(output), monitor=list(driver.commands),
                 odom=list(driver.odom), samples=samples)


def one(path, config):
    from runtime_v11 import process
    if (ROOT/".env").exists():
        raise RuntimeError("clean snapshot only")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_PARTITION="fixed_"+secrets.token_hex(16), GZ_IP="127.0.0.1",
                      HERMES_SIM_DECEL=str(config["brake"]))
    os.environ["PYTHONPATH"] = str(ROOT)+os.pathsep+os.environ.get("PYTHONPATH", "")
    d = dict(**config, cases=[], environment="Gazebo", complete=False,
             sha256={n: digest(ROOT/n) for n in SOURCES})
    with path.open("x") as out:
        try:
            with ExitStack() as stack:
                folder = Path(stack.enter_context(TemporaryDirectory()))
                path = world(folder, d)
                d.update(world_sha256=digest(path), model_sha256=digest(folder/"perseverance/model.sdf"))
                link = Link()
                stack.callback(link.close)
                os.environ.update(HERMES_SIM_MONITOR_PID=str(link.worker.pid), GZ_SIM_RESOURCE_PATH=str(folder))
                sim = stack.enter_context(process("gz", "sim", "-s", "-r", "--headless-rendering", str(path),
                                                  stdout=subprocess.DEVNULL))
                exercise(stack, d, link)
                if sim.poll() is not None:
                    raise RuntimeError("server exited")
            d["complete"] = True
        except Exception as exc:
            d["failure"] = type(exc).__name__
            raise
        finally:
            print(json.dumps(d, allow_nan=False, separators=(",", ":")), file=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--one", choices=dict(conditions()))
    args = parser.parse_args()
    args.folder.mkdir(parents=True, exist_ok=True)
    failed = []
    for key, config in conditions():
        prior = list(args.folder.glob(key+"-*.json"))
        if args.one:
            if key == args.one:
                one(args.folder/f"{key}-{len(prior)+1}.json", config)
                return
        elif not any(json.loads(p.read_bytes())["complete"] for p in prior):
            print(key, flush=True)
            result = subprocess.run([sys.executable, __file__, str(args.folder), "--one", key])
            if result.returncode:
                failed.append(key)
                if len(failed) >= 3:
                    break
    if failed:
        raise SystemExit(f"Review incomplete attempts before resuming: {failed}")


if __name__ == "__main__":
    main()
