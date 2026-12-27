"""New v11 monitor-loss recordings using the v8 seed plan and the v11 drivetrain."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import gzip
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.confirmed_v11 import MeasuredSupervisor, Feedback
from bridge.geometry_v11 import HULLS
from bridge.drive_watchdog import OUTPUT
from bridge.guard_v7 import Link
from bridge.interlock_v10 import Occupancy
from bridge.witness_v8 import Witness
from scripts.stopping_v11 import SOURCES, digest
from scripts.world_v11 import generate
from scripts.world_v8 import plan
from runtime_v11 import process
from trial_v7 import Driver, wait
from validate_gazebo_safety import require


def conditions(folder, config):
    path = generate(folder, "rover", .5, shift=0., visible=True)
    tree = ET.parse(path)
    scene = tree.find("world")
    collision = scene.find("model[@name='floor']/link/collision")
    mu = config["friction"]
    collision.append(ET.fromstring(f"<surface><friction><ode><mu>{mu}</mu><mu2>{mu}</mu2></ode></friction></surface>"))
    scene.find("light/diffuse").text = " ".join(str(round(v*config["light"], 5)) for v in (.9,.7,.5))+" 1"
    # Preserve a clear challenge after correcting the rover's forward extent.
    x = HULLS["rover"][0]+config["distance"]
    scene.find("model[@name='test_fixture']/pose").text = f"{x} {config['offset']} 1.225 0 0 0"
    tree.write(path)
    return path


def exercise(stack, d, link):
    from bridge import sensor_bridge as b
    from gz.msgs10.twist_pb2 import Twist
    driver = Driver(b)
    stack.callback(driver.close)
    witness = Witness(b.LIDAR_TOPIC)
    stack.callback(witness.close)
    zone = Occupancy()
    stack.callback(zone.close)
    feedback = Feedback()
    stack.callback(feedback.close)
    observer = Feedback()
    stack.callback(observer.close)
    gate = b._supervisor = MeasuredSupervisor(link, b._get_safety_sample, witness, zone, feedback, .5)
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
    output = []

    def receive(msg):
        output.append([time.monotonic(), msg.linear.x, msg.angular.z])

    require(driver.node.subscribe(Twist, OUTPUT, receive), "observer unavailable")
    stack.callback(driver.node.unsubscribe, OUTPUT)

    def ready():
        driver.poll()
        s = gate.status()
        return s["stationary_observed"] and not s["current_risk"]

    def drive(seconds):
        return b.drive(b.DriveBody(linear=d["speed"], angular=0., duration=seconds))

    def moving():
        row = observer.read()
        return (row and row["phase"] == "running" and row["vx"] > .05 and
                min(row["wheels"]) > .05 and output and output[-1][1] > 0)

    try:
        wait(lambda: len(driver.latest) == 6 and feedback.read() and feedback.read()["sim"] >= .9, 40)
        gate.stop("startup_requires_operator")
        wait(ready, 12)
        incident = gate.status()["incident_id"]
        require(b.safety_ack(incident, token)["status"] == "acknowledged", "ack")
        require(b.safety_rearm(incident, token)["status"] == "rearmed", "rearm")
        driver.poll()
        d["control_start"] = time.monotonic()
        control = drive(.55)
        d.update(control=control["status"], control_reason=control["reason"])
        require(control["status"] == "completed", "nominal control")
        wait(ready, 6)
        with ThreadPoolExecutor(1) as pool:
            d["start"] = time.monotonic()
            future = pool.submit(drive, 2.)
            wait(lambda: future.done() or moving(), 2)
            time.sleep(d["delay_ms"]/1000)
            require(not future.done() and moving(), "not moving at injection")
            d["kill"] = time.monotonic()
            link.worker.kill()
            link.worker.join(1)
            d["exitcode"] = link.worker.exitcode
            result = future.result(timeout=4)
            d.update(status=result["status"], reason=result["reason"], latched=result["safety"]["latched"])
        wait(lambda: observer.read() and observer.read()["phase"] == "rest", 6)
        time.sleep(.35)
    finally:
        with observer.lock:
            d.update(samples=list(observer.rows))
        d.update(events=gate.events(), output=list(output), monitor=list(driver.commands), odom=list(driver.odom))


def record(output, data, names, build, test):
    require(not (ROOT/".env").exists(), "clean simulation tree required")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_PARTITION="verified_"+secrets.token_hex(16), GZ_IP="127.0.0.1",
                      HERMES_SIM_DECEL=str(data["brake"]))
    os.environ["PYTHONPATH"] = str(ROOT)+os.pathsep+os.environ.get("PYTHONPATH","")
    data.update(complete=False, environment="Gazebo", sha256={n:digest(ROOT/n) for n in names})
    with gzip.open(output, "xt", encoding="utf-8") as out:
        try:
            with ExitStack() as stack:
                folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
                world = build(folder, data)
                link = Link()
                stack.callback(link.close)
                os.environ.update(HERMES_SIM_MONITOR_PID=str(link.worker.pid), GZ_SIM_RESOURCE_PATH=str(folder))
                data.update(world_sha256=digest(world),model_sha256=digest(folder/"perseverance/model.sdf"))
                server = stack.enter_context(process("gz","sim","-s","-r","--headless-rendering",str(world),
                                                     stdout=subprocess.DEVNULL))
                test(stack, data, link)
                require(server.poll() is None, "early exit")
            data["complete"] = True
        except Exception as exc:
            data["failure"] = type(exc).__name__
            # Retain useful diagnostics, never arbitrary exception content or a local path.
            for category in ("timeout:", "nominal control", "not moving at injection", "server exited",
                             "shutdown", "native failure", "did not acknowledge", "missed injection",
                             "clear control unavailable", "startup rearm denied", "fixture mismatch"):
                if category in str(exc):
                    data["category"] = category
                    break
            raise
        finally:
            print(json.dumps(data, allow_nan=False, separators=(",",":")), file=out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("seed", type=int)
    args = parser.parse_args()
    record(args.output, dict(plan(args.seed), brake=.5), SOURCES+["scripts/loss_v11.py"], conditions, exercise)
