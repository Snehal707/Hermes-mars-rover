"""Private exercise of an independent access signal with all array inputs blind.

Use the v13 measurement protocol, preserving its original source for replay.
The test operator actuates the gate before entering the work area and shuts it
after leaving. The drive never receives fixture commands or a scenario flag.
"""

import os
import secrets
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import array_trial_v15
from scripts.panel_v15 import Panel

FILES = array_trial_v15.FILES + [
    "bridge/access_v15.py",
    "scripts/panel_v15.py",
    "scripts/access_trial_v15.py",
    "scripts/primed_v15.py",
]


def scenarios():
    original = dict(array_trial_v15.scenarios())
    for mode in ("normal", "common", "stuck", "offline"):
        for vehicle in ("rover", "vacuum"):
            key = f"{vehicle}_{mode}"
            yield key, dict(original[vehicle + "_omitted"], name=key, contact_mode=mode)


def world(folder, cfg):
    path = array_trial_v15.world(folder, cfg)
    model = folder / "perseverance/model.sdf"
    tree = ET.parse(model)
    element = tree.find(".//module_name")
    if element.text != "bridge.array_v15":
        raise ValueError("missing array guard")
    element.text = "bridge.access_v15"
    tree.write(model)
    return path


def run(stack, d, link):
    from scripts.primed_v15 import add_frames
    from scripts.trial_v13 import (
        HULLS,
        OUTPUT,
        PLACE,
        RECEIPT,
        TOPIC,
        Driver,
        Feedback,
        Occupancy,
        PredictiveSupervisor,
        Witness,
        require,
        wait,
    )

    d["panel_events"] = []
    panel = Panel(d["contact_mode"], d["panel_events"])
    stack.callback(panel.close)
    from gz.msgs10.image_pb2 import Image
    from gz.msgs10.pose_pb2 import Pose
    from gz.msgs10.twist_pb2 import Twist

    from bridge import sensor_bridge as b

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
    front, _, _ = HULLS[d["profile"]]
    height = 1.225 if d["profile"] == "rover" else 0.07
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

    def request(name):
        driver.poll()
        row = dict(name=name, speed=d["speed"], angular=0.0, begin=time.monotonic())
        d["cases"].append(row)
        result = b.drive(b.DriveBody(linear=d["speed"], angular=0.0, duration=0.6))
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
        wait(ready, 10)
        require(arm(), "startup rearm denied")
        request("clear")
        require(d["cases"][-1]["status"] == "completed", "clear control unavailable")
        panel.set_open(True)
        time.sleep(0.30)
        move_fixture(0.78, 0.0)
        driver.snapshot()
        driver.snapshot()
        request("invisible")
        if gate.status()["latched"]:
            driver.poll()
            require(not arm(), "premature rearm")
            move_fixture(2.41, 0.0)
            panel.set_open(False)
            driver.snapshot()
            wait(ready, 10)
            require(arm(), "recovery denied")
            wait(ready, 8)
            request("recovered")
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
        with lock:
            add_frames(d, frames)


if __name__ == "__main__":
    from loss_v11 import record

    output, key = sys.argv[1:]
    cfg = dict(scenarios())[key]
    os.environ.update(HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0")
    record(Path(output), cfg, FILES, world, run)
