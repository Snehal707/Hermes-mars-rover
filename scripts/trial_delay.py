"""One disposable Gazebo trial of a delayed or absent scripted operator."""
import argparse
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
from bridge.guard_v7 import Link
from bridge.witness_v8 import Witness, WitnessedSupervisor
from scripts.delay_plan import plan, SOURCES
from scripts.world_v7 import build
from trial_v7 import Driver, wait
from validate_gazebo_safety import process, require


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exercise(stack, d):
    from bridge import sensor_bridge as b
    from gz.msgs10.twist_pb2 import Twist
    link = Link()
    stack.callback(link.close)
    driver = Driver(b)
    stack.callback(driver.close)
    witness = Witness(b.LIDAR_TOPIC)
    stack.callback(witness.close)
    gate = b._supervisor = WitnessedSupervisor(link, b._get_safety_sample, witness)
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
    output = []

    def observe(msg):
        output.append([time.monotonic(), msg.linear.x, msg.angular.z])

    require(driver.node.subscribe(Twist, OUTPUT, observe), "output observer")
    stack.callback(driver.node.unsubscribe, OUTPUT)

    def clear():
        driver.poll()
        s = gate.status()
        return s["stationary_observed"] and not s["current_risk"] and s["lidar_min_m"] >= 1

    def obstacle():
        driver.poll()
        s = gate.status()
        return s["current_risk"] == "obstacle_inside_clearance" and 0 < s["lidar_min_m"] < 1

    def acknowledge():
        require(b.safety_ack(incident, token)["status"] == "acknowledged", "ack refused")

    def rearm():
        require(b.safety_rearm(incident, token)["status"] == "rearmed", "rearm refused")

    def drive(label, expected="hazard_stop"):
        r = b.drive(b.DriveBody(linear=.12, angular=0, duration=.35))
        d["requests"].append([label, r["request_id"]])
        require(r["status"] == expected, label + " " + r["status"])

    def checkpoint():
        state = gate.status()
        fields = ("incident_id", "latched", "operator_required", "current_risk", "acknowledged",
                  "stationary_observed", "zero_command_published", "lidar_min_m", "sensor_health")
        d["samples"].append(dict(at=time.monotonic(), **{k: state[k] for k in fields}))
        require(state["latched"] and state["incident_id"] == incident, "lost latch")

    try:
        wait(lambda: len(driver.latest) == 6, 45)
        time.sleep(.3)
        gate.stop("startup_requires_operator")
        wait(clear)
        wait(lambda: len(output) >= 3)
        incident = gate.status()["incident_id"]
        acknowledge()
        rearm()
        driver.place(d["x"], d["y"])
        wait(obstacle)
        drive("obstacle")
        incident = gate.status()["incident_id"]
        driver.place(4, 0)
        wait(clear)
        checkpoint()
        drive("clear_but_locked")
        wait(clear)
        if d["mode"] == "expired":
            acknowledge()
        # Measure from a confirmed clear, stationary and locked checkpoint.
        checkpoint()
        d["start"] = d["samples"][-1]["at"]
        end = d["start"] + d["wait_s"]
        while time.monotonic() < end:
            driver.poll()
            checkpoint()
            time.sleep(min(.20, max(0., end - time.monotonic())))
        wait(clear)
        checkpoint()
        if d["mode"] == "absent":
            drive("unattended")
        else:
            if d["mode"] == "expired":
                result = b.safety_rearm(incident, token)
                require(result.get("reason") == "ack_required_or_expired", "expiry")
                drive("expired")
                wait(clear)
            acknowledge()
            drive("ack_only")
            wait(clear)
            checkpoint()
            rearm()
            time.sleep(.15)
            require(not any(v or w for _, v, w in output), "motion before fresh request")
            drive("fresh", "completed")
        last = time.monotonic()
        wait(lambda: driver.odom[-1][0] >= last + .8 and abs(driver.odom[-1][2]) <= .001, 8)
        d["end"] = gate.status()["latched"]
    finally:
        d.update(events=gate.events(), output=list(output), odom=list(driver.odom),
                 monitor=list(driver.commands))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("seed", type=int)
    args = parser.parse_args()
    require(not (ROOT/".env").exists(), "use a clean extraction")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_IP="127.0.0.1", GZ_PARTITION="delay_"+secrets.token_hex(16),
                      PYTHONPATH=os.pathsep.join((str(ROOT), os.environ.get("PYTHONPATH", ""))))
    d = dict(environment="Gazebo", participants=0, complete=False, requests=[], samples=[],
             sha256={n: digest(ROOT/n) for n in SOURCES}, **plan(args.seed))
    with args.output.open("x") as out:
        try:
            with ExitStack() as stack:
                folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
                world = build(folder, args.seed)
                install(folder)
                d.update(world_sha256=digest(world), model_sha256=digest(folder/"perseverance/model.sdf"))
                os.environ["GZ_SIM_RESOURCE_PATH"] = str(folder)
                sim = stack.enter_context(process("gz","sim","-s","-r","--headless-rendering",
                                                  str(world), stdout=subprocess.DEVNULL))
                exercise(stack, d)
                require(sim.poll() is None, "simulator exited")
            d["complete"] = True
        except Exception as exc:
            d["failure_type"] = type(exc).__name__
            raise
        finally:
            print(json.dumps(d, allow_nan=False), file=out)


if __name__ == "__main__":
    main()
