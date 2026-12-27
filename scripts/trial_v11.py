"""One private Gazebo server. Only the test driver receives the scenario and fixture positions."""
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
from bridge.confirmed_v11 import Feedback, MeasuredSupervisor
from bridge.drive_watchdog import OUTPUT
from bridge.guard_v7 import Link
from bridge.interlock_v10 import Occupancy
from bridge.geometry_v11 import HULLS, required
from bridge.witness_v8 import Witness
from scripts.world_v11 import generate
from trial_v7 import Driver, wait
from trial_v10 import digest
from validate_gazebo_safety import require
from runtime_v11 import process


def place(driver, x, y, height):
    from gz.msgs10.pose_pb2 import Pose
    from gz.msgs10.boolean_pb2 import Boolean
    msg = Pose(name="test_fixture")
    msg.position.x, msg.position.y, msg.position.z = x, y, height
    msg.orientation.w = 1
    ok, result = driver.node.request("/world/mars_surface/set_pose", msg, Pose, Boolean, 3000)
    require(ok and result.data, "placement failed")


def run(stack, d, link):
    from bridge import sensor_bridge as b
    from gz.msgs10.twist_pb2 import Twist
    driver = Driver(b)
    stack.callback(driver.close)
    witness = Witness(b.LIDAR_TOPIC)
    stack.callback(witness.close)
    occupancy = Occupancy()
    stack.callback(occupancy.close)
    observer = Feedback()
    stack.callback(observer.close)
    feedback = Feedback()
    stack.callback(feedback.close)
    gate = b._supervisor = MeasuredSupervisor(link, b._get_safety_sample, witness, occupancy,
                                               feedback, d["brake"])
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
    outputs = []

    def observe(msg):
        outputs.append([time.monotonic(), msg.linear.x, msg.angular.z])

    require(driver.node.subscribe(Twist, OUTPUT, observe), "observer unavailable")
    stack.callback(driver.node.unsubscribe, OUTPUT)
    vacuum = d["profile"] == "vacuum"
    front, half_width, _ = HULLS[d["profile"]]
    speed, mode = d["speed"], d["mode"]
    shift = d["shift"]
    z = .07 if vacuum else 1.225

    def ready():
        driver.poll()
        s = gate.status()
        return s["stationary_observed"] and (
            s["current_risk"] == "geometry_unavailable" if mode == "visual_only" else not s["current_risk"])

    def rearm():
        incident = gate.status()["incident_id"]
        require(b.safety_ack(incident, token)["status"] == "acknowledged", "ack")
        r = b.safety_rearm(incident, token)
        d["arms"].append([r["status"], r.get("reason")])

    def request(name, seconds, action=None):
        driver.poll()
        row = dict(name=name, seconds=seconds, begin=time.monotonic(), sample=asdict(b._get_safety_sample()))
        d["cases"].append(row)
        body = b.DriveBody(linear=speed, angular=0., duration=seconds)
        if action:
            with ThreadPoolExecutor(1) as pool:
                future = pool.submit(b.drive, body)
                wait(lambda: future.done() or (feedback.read() and feedback.read()["phase"] == "running"
                     and min(feedback.read()["wheels"]) >= speed*.92 and feedback.read()["vx"] >= speed*.90), 2.1)
                require(not future.done(), "injection missed")
                before = feedback.read()
                row.update(trigger=time.monotonic(), pre=before)
                if action in ("intrusion","approach"):
                    # A previously hidden object enters just beyond the fixed clearance.
                    initial = 1.02 if action == "intrusion" else required(speed, d["brake"])+.012
                    x = before["x"]+front+.09+initial
                    row.update(fixture_x=x, fixture_y=0.)
                    place(driver, x+shift, 0., z)
                elif action == "feedback_unplugged":
                    feedback.close()
                elif action == "monitor_loss":
                    link.worker.kill()
                    link.worker.join(1)
                    row["exitcode"] = link.worker.exitcode
                elif action == "emergency":
                    b.safety_stop()
                row["reply"] = time.monotonic()
                result = future.result(timeout=6)
            # Wait for independent physics even if the bridge lost its subscription.
            wait(lambda: observer.read() and observer.read()["phase"] == "rest", 6.)
            time.sleep(.45)
        else:
            result = b.drive(body)
            if name == "drive_unplugged":
                wait(lambda: observer.read() and observer.read()["phase"] == "rest", 5.)
            time.sleep(.30)
        row.update(ticket=result.get("ticket"), request=result.get("request_id"), status=result["status"], reason=result["reason"],
                   latched=result["safety"]["latched"], end=time.monotonic())
        print(name, row["status"], row["reason"], flush=True)

    try:
        wait(lambda: len(driver.latest) == 6 and feedback.read() is not None, 35)
        wait(lambda: feedback.read() and feedback.read()["sim"] >= .9, 12)
        gate.stop("startup_requires_operator")
        wait(ready, 12)
        rearm()
        if mode == "visual_only":
            request(mode, .45)
            return
        require(d["arms"][-1][0] == "rearmed", "startup rearm denied")
        if mode in ("drive_unplugged", "feedback_unplugged", "monitor_loss", "emergency", "intrusion", "approach"):
            request(mode, 2., None if mode == "drive_unplugged" else mode)
            return
        request("clear", .55)
        if mode == "clear":
            return
        require(d["cases"][-1]["status"] == "completed", "clear control unavailable")
        rng = random.Random(d["seed"])
        dist, angle = rng.uniform(.51, .82), rng.uniform(-.38, .38)
        x, y = .3+dist*math.cos(angle), dist*math.sin(angle)
        if mode in ("edge", "beside", "front", "visible"):
            x = feedback.read()["x"] + front + .09 + dist
            y = {"edge": half_width+.20, "beside": half_width+.30}.get(mode, 0.)
        d.update(fixture_x=x, fixture_y=y)
        place(driver, x+shift, y, z)
        driver.snapshot()
        driver.snapshot()
        request(mode, .55)
        if gate.status()["latched"]:
            driver.poll()
            rearm()
            place(driver, 4+shift, 0., z)
            driver.snapshot()
            wait(ready, 6)
            rearm()
            request("recovered", .55)
    finally:
        with observer.lock:
            samples = list(observer.rows)
        d.update(events=gate.events(), output=list(outputs), monitor=list(driver.commands),
                 odom=list(driver.odom), samples=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("profile", choices=("rover", "vacuum"))
    parser.add_argument("mode", choices=("clear", "offset", "front", "edge", "beside", "hidden", "visible",
                        "intrusion", "approach", "drive_unplugged", "feedback_unplugged", "monitor_loss", "emergency", "visual_only"))
    parser.add_argument("--speed", type=float, choices=(.06,.10,.15), default=.10)
    parser.add_argument("--brake", type=float, choices=(.25,.5), default=.5)
    parser.add_argument("--seed", type=int, choices=(851,852), default=852)
    args = parser.parse_args()
    require(not (ROOT/".env").exists(), "clean snapshot only")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    os.environ.update(GZ_PARTITION="verified_"+secrets.token_hex(16), GZ_IP="127.0.0.1",
                      HERMES_SIM_DECEL=str(args.brake))
    os.environ["PYTHONPATH"] = str(ROOT)+os.pathsep+os.environ.get("PYTHONPATH","")
    sources = ["bridge/"+name+".py" for name in ("geometry_v11","confirmed_v11","server_v11",
               "interlock_v10","guard_v7","drive_watchdog","sensor_bridge","safety_supervisor","witness_v8")]
    sources += ["scripts/"+name+".py" for name in ("trial_v7","trial_v10","trial_v11","world_v7","world_v8",
                "world_v10","world_v11","validate_gazebo_safety","runtime_v11")]
    sources += ["simulation/models/perseverance/model.sdf","simulation/worlds/mars_terrain.sdf"]
    data = dict(complete=False, environment="Gazebo", arms=[], cases=[], profile=args.profile, mode=args.mode,
                seed=args.seed, speed=args.speed, brake=args.brake, shift=0. if args.mode in ("hidden","visible") else 2.,
                sha256={n:digest(ROOT/n) for n in sources})
    with args.output.open("x") as out:
        try:
            with ExitStack() as stack:
                folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
                fault = args.mode if args.mode in ("drive_unplugged","feedback_unplugged","visual_only") else "none"
                world = generate(folder, args.profile, args.brake, fault, data["shift"], args.mode == "visible")
                link = Link()
                stack.callback(link.close)
                os.environ.update(HERMES_SIM_MONITOR_PID=str(link.worker.pid), GZ_SIM_RESOURCE_PATH=str(folder))
                data.update(world_sha256=digest(world),model_sha256=digest(folder/"perseverance/model.sdf"))
                sim = stack.enter_context(process("gz","sim","-s","-r","--headless-rendering",str(world),
                                                  stdout=subprocess.DEVNULL))
                run(stack, data, link)
                require(sim.poll() is None, "server exited")
            data["complete"] = True
        except Exception as exc:
            data["failure"] = type(exc).__name__
            raise
        finally:
            print(json.dumps(data, allow_nan=False, separators=(",",":")), file=out)


if __name__ == "__main__":
    main()
