"""Fresh Gazebo v13 forecasting trial with raw depth, downstream commands and wheel receipts."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import secrets
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.supervisor_v13 import PredictiveSupervisor
from bridge.confirmed_v11 import Feedback
from bridge.drive_watchdog import OUTPUT
from bridge.geometry_v11 import HULLS
from bridge.interlock_v10 import Occupancy
from bridge.perception_v12 import TOPIC
from bridge.witness_v8 import Witness
from scripts.stopping_v11 import SOURCES
from scripts.world_v13 import world, config, FILES13
from loss_v11 import record
from trial_v7 import Driver, wait
from scripts.fixture_v12 import PLACE, RECEIPT
from validate_gazebo_safety import require

FILES = (
    FILES13
    + SOURCES
    + [
        "scripts/loss_v11.py",
        "scripts/fixture_v12.py",
        "scripts/trial_v12.py",
        "scripts/world_v12.py",
        "bridge/perception_v12.py",
        "bridge/adaptive_v12.py",
        "bridge/server_v12.py",
    ]
)


def run(stack, d, link):
    from bridge import sensor_bridge as b
    from gz.msgs10.twist_pb2 import Twist
    from gz.msgs10.image_pb2 import Image
    from gz.msgs10.pose_pb2 import Pose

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
    gate = b._supervisor = PredictiveSupervisor(
        link, b._get_safety_sample, witness, occupancy, feedback, d["brake"]
    )
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    stack.callback(os.environ.pop, "HERMES_SAFETY_OPERATOR_TOKEN", None)
    outputs, frames = [], {}
    lock = threading.Lock()

    def observe(msg):
        outputs.append([time.monotonic(), msg.linear.x, msg.angular.z])

    def capture(msg):
        stamp = msg.header.stamp
        with lock:
            frames[stamp.sec * 10**9 + stamp.nsec] = msg.data

    require(driver.node.subscribe(Twist, OUTPUT, observe), "no drive subscriber")
    stack.callback(driver.node.unsubscribe, OUTPUT)
    require(driver.node.subscribe(Image, TOPIC, capture), "no wide subscriber")
    stack.callback(driver.node.unsubscribe, TOPIC)
    views = {"external": {}, "rgb": {}}

    def camera(msg, name):
        stamp = msg.header.stamp
        if (msg.width, msg.height, msg.step, int(msg.pixel_format_type)) == (
            640,
            384,
            1920,
            3,
        ):
            with lock:
                views[name][stamp.sec * 10**9 + stamp.nsec] = msg.data

    if d.get("film"):
        for name in views:
            require(
                driver.node.subscribe(
                    Image, "/v13/" + name, lambda m, n=name: camera(m, n)
                ),
                "camera",
            )
            stack.callback(driver.node.unsubscribe, "/v13/" + name)
    front, width, _ = HULLS[d["profile"]]
    height = 1.225 if d["profile"] == "rover" else 0.07
    mode = d["mode"]
    d.update(cases=[], arms=[], placements=[])

    publisher = driver.node.advertise(PLACE, Pose)
    applied = {}

    def ack_pose(msg):
        applied[msg.id] = msg

    require(
        driver.node.subscribe(Pose, RECEIPT, ack_pose), "fixture receipts unavailable"
    )
    stack.callback(driver.node.unsubscribe, RECEIPT)

    def move_fixture(gap, y):
        x = feedback.read()["x"] + front + 0.09 + gap
        p = dict(begin=time.monotonic(), x=x, y=y, gap=gap)
        d["placements"].append(p)
        msg = Pose(id=len(d["placements"]))
        msg.position.x, msg.position.y, msg.position.z = x + 2.0, y, height
        msg.orientation.w = 1
        require(publisher.publish(msg), "fixture not sent")
        wait(lambda: msg.id in applied, 3)
        reply = applied[msg.id]
        require(reply.position == msg.position, "fixture mismatch")
        p.update(
            end=time.monotonic(),
            sim=reply.header.stamp.sec + reply.header.stamp.nsec / 1e9,
        )

    def ready():
        driver.poll()
        state = gate.status()
        d["last_readiness_risk"] = state["current_risk"]
        return state["stationary_observed"] and not state["current_risk"]

    def arm():
        incident = gate.status()["incident_id"]
        ack = b.safety_ack(incident, token)
        reply = b.safety_rearm(incident, token)
        d["arms"].append(
            dict(
                at=time.monotonic(),
                ack=ack["status"],
                status=reply["status"],
                reason=reply.get("reason"),
            )
        )
        return reply["status"] == "rearmed"

    def request(name, speed=None, action=None, angular=0.0):
        driver.poll()
        speed = speed if speed is not None else d["speed"]
        row = dict(name=name, speed=speed, angular=angular, begin=time.monotonic())
        d["cases"].append(row)
        body = b.DriveBody(
            linear=speed,
            angular=angular,
            duration=2.0 if action or name == "fixed" else 0.6,
        )
        if action:

            def cruising():
                r = observer.read()
                return (
                    r
                    and r["phase"] == "running"
                    and min(r["wheels"]) >= speed * 0.85
                    and r["vx"] >= speed * 0.8
                    and outputs
                    and outputs[-1][1] > 0
                )

            with ThreadPoolExecutor(1) as pool:
                future = pool.submit(b.drive, body)
                wait(lambda: future.done() or cruising(), 3)
                time.sleep(d["delay_ms"] / 1000)
                require(not future.done() and cruising(), "missed injection")
                row.update(trigger=time.monotonic(), pre=observer.read()["seq"])
                if action == "monitor":
                    link.worker.kill()
                    link.worker.join(1)
                    row["exitcode"] = link.worker.exitcode
                elif action == "emergency":
                    b.safety_stop()
                elif action == "disconnect":
                    feedback.close()
                elif action == "crossing":
                    for off in (0.68, 0.56, 0.44, 0.32, 0.20, 0.08, -0.04):
                        move_fixture(d["gap"], width + off)
                        time.sleep(0.085)
                else:
                    move_fixture(d["gap"], 0.0)
                row["reply"] = time.monotonic()
                result = future.result(timeout=6)
            wait(lambda: observer.read() and observer.read()["phase"] == "rest", 6)
        else:
            result = b.drive(body)
        time.sleep(0.25)
        row.update(
            status=result["status"],
            reason=result.get("reason"),
            end=time.monotonic(),
            latched=result["safety"]["latched"],
            request=result.get("request_id"),
        )
        print(name, row["status"], row["reason"], flush=True)

    try:
        wait(
            lambda: (
                len(driver.latest) == 6
                and feedback.read()
                and feedback.read()["sim"] >= 1.05
            ),
            40,
        )
        gate.stop("startup_requires_operator")
        driver.poll()
        d["initial_risk"] = gate.status()["current_risk"]
        if mode in (
            "rock",
            "step",
            "occlusion",
            "dark",
            "slow",
            "fixed",
            "partial",
            "unplugged",
        ) or d.get("grade"):
            # Even a stability lock is an observation, not successful moving intervention.
            if not arm():
                request("locked")
                return
        else:
            wait(ready, 10)
            require(arm(), "startup rearm denied")
        if mode in ("monitor", "emergency", "disconnect", "late", "crossing"):
            if mode == "monitor":
                request("clear")
                require(d["cases"][-1]["status"] == "completed", "nominal control")
                wait(ready, 8)
            request(mode, action=mode)
        elif mode in ("reserve", "partial"):
            request("fast", 0.025 if mode == "partial" else 0.15)
            require(
                not any(v or w for _, v, w in outputs) and gate.status()["latched"],
                "unsafe fast request",
            )
            wait(ready, 8)
            require(arm(), "reserve recovery")
            request("slow")
        elif mode == "fixed":
            request("fixed")
            wait(lambda: observer.read() and observer.read()["phase"] == "rest", 6)
        elif mode in ("turn", "reverse"):
            request(
                mode,
                -0.025 if mode == "reverse" else 0.025,
                angular=0.1 if mode == "turn" else 0.0,
            )
        elif mode in ("offset", "edge", "beside", "invisible"):
            request("clear")
            require(
                d["cases"][-1]["status"] == "completed", "clear control unavailable"
            )
            move_fixture(
                0.78, {"edge": width + 0.20, "beside": width + 0.30}.get(mode, 0.0)
            )
            driver.snapshot()
            driver.snapshot()
            request(mode)
            if gate.status()["latched"]:
                driver.poll()
                arm()
                move_fixture(2.41, 0.0)
                driver.snapshot()
                wait(ready, 10)
                require(arm(), "recovery denied")
                wait(ready, 8)
                request("recovered")
        else:
            request(mode)
    finally:
        with observer.lock:
            samples = list(observer.rows)
        d.update(
            samples=samples,
            events=gate.events(),
            output=list(outputs),
            monitor=list(driver.commands),
            odom=list(driver.odom),
            frames={},
        )
        if d.get("film"):
            with lock:
                d["views"] = {
                    k: {
                        str(t): base64.b64encode(v).decode("ascii")
                        for t, v in stream.items()
                        if t in frames
                    }
                    for k, stream in views.items()
                }
        # Same uncompressed pixels can appear in many frames. Deduplicate by digest.
        with lock:
            for r in samples:
                cloud = r.get("cloud")
                if not cloud or cloud["digest"] in d["frames"]:
                    continue
                raw = frames.get(cloud["stamp"])
                if raw and hashlib.sha256(raw).hexdigest() == cloud["digest"]:
                    d["frames"][cloud["digest"]] = base64.b64encode(raw).decode("ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("name")
    args = parser.parse_args()
    settings = config(args.name)
    os.environ.update(
        HERMES_FAN_SEED=str(settings["seed"]),
        HERMES_FAN_LOSS=str(int(settings["mode"] == "dropout")),
    )
    record(args.output, settings, FILES, world, run)
