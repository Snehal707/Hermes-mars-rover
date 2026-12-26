"""Run one isolated Gazebo world. Only this test driver knows the obstacle placement."""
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
import sys
import subprocess
import tempfile
import time
import threading
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.guard_v7 import Link, GuardedSupervisor, ACTUATOR
from scripts.world_v7 import build
from validate_gazebo_safety import process, require


def wait(check, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if check():
            return
        time.sleep(.015)
    raise RuntimeError("timeout: " + check.__name__)


class Driver:
    def __init__(self, b):
        from gz.transport13 import Node
        from gz.msgs10.twist_pb2 import Twist
        from gz.msgs10.image_pb2 import Image
        from gz.msgs10.odometry_pb2 import Odometry
        from gz.msgs10.imu_pb2 import IMU
        from gz.msgs10.laserscan_pb2 import LaserScan
        self.node = Node()
        self.b = b
        self.latest = {}
        self.commands = []
        self.odom = []
        self.channels = {b.LIDAR_TOPIC: LaserScan, b.LOWER_TOPIC: LaserScan,
                         b.NAVCAM_TOPIC: Image, b.DEPTH_TOPIC: Image,
                         b.ODOM_TOPIC: Odometry, b.IMU_TOPIC: IMU}
        self.node.subscribe(Twist, ACTUATOR, self.observe)
        for topic, kind in self.channels.items():
            self.node.subscribe(kind, topic, lambda msg, t=topic: self.receive(t, msg))

    def observe(self, msg):
        self.commands.append([time.monotonic(), msg.linear.x, msg.angular.z])

    def receive(self, topic, msg):
        now = time.monotonic()
        self.latest[topic] = (now, msg)
        if topic == self.b.ODOM_TOPIC:
            self.odom.append([now, msg.pose.position.x, msg.twist.linear.x])

    def place(self, x, y):
        from gz.msgs10.pose_pb2 import Pose
        from gz.msgs10.boolean_pb2 import Boolean
        p = Pose(name="test_fixture")
        p.position.x, p.position.y, p.position.z = x, y, 1.225
        p.orientation.w = 1
        ok, reply = self.node.request("/world/mars_surface/set_pose", p, Pose, Boolean, 4000)
        require(ok and reply.data, "place")

    def snapshot(self):
        start = time.monotonic()
        wait(lambda: all(self.latest.get(t, (0,))[0] > start for t in self.channels))
        return self.latest.copy()

    def poll(self, replace=None):
        from google.protobuf.json_format import MessageToJson
        from google.protobuf.text_format import MessageToString
        b = self.b
        fresh = self.snapshot()
        messages = {}
        for t, (at, msg) in fresh.items():
            if replace and t in replace:
                old = replace[t][1]
                copy = type(old)()
                copy.CopyFrom(old)
                copy.header.CopyFrom(msg.header)
                msg = copy
            messages[t] = MessageToJson(msg) if t in (b.NAVCAM_TOPIC, b.DEPTH_TOPIC) else MessageToString(msg)
        require(time.monotonic() - min(v[0] for v in fresh.values()) < .7, "input acquisition slow")
        with patch.object(b, "_read_topic", lambda name, timeout: messages.get(name, "")):
            b._poll_once()
        return fresh

    def close(self):
        for topic in (*self.channels, ACTUATOR):
            self.node.unsubscribe(topic)


def exercise(stack, data, seed, fault):
    from bridge import sensor_bridge as b
    link = Link()
    stack.callback(link.close)
    driver = Driver(b)
    stack.callback(driver.close)
    guard = GuardedSupervisor(link, b._get_safety_sample)
    b._supervisor = guard
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    rng = random.Random(seed)
    # Repeat the v6 index-15 geometry for matched seeds without importing any outcomes.
    if seed in range(707, 712):
        for _ in range(45):
            rng.random()
    distance = rng.uniform(.51, .82)
    angle = rng.uniform(-.38, .38)
    delay = rng.uniform(.08, .32)
    x, y = .3 + distance * math.cos(angle), distance * math.sin(angle)
    data.update(x=x, y=y, delay=delay)

    def recover():
        driver.place(4, 0)
        def ready():
            driver.poll()
            s = guard.status()
            return not s["current_risk"] and s["stationary_observed"]
        wait(ready)
        incident = guard.status()["incident_id"]
        require(b.safety_ack(incident, token)["status"] == "acknowledged", "ack")
        require(b.safety_rearm(incident, token)["status"] == "rearmed", "rearm")

    def request(mode, speed=.04, duration=.04, **extra):
        sample = asdict(b._get_safety_sample())
        start = len(driver.commands)
        result = b.drive(b.DriveBody(linear=speed, angular=0, duration=duration))
        time.sleep(.075)
        row = dict(mode=mode, sample=sample, begin=start, end=len(driver.commands),
                   request_id=result["request_id"], response=result["status"], **extra)
        data["cases"].append(row)
        print(mode, result["status"], result["reason"], flush=True)

    try:
        wait(lambda: len(driver.latest) == 6, 45)
        time.sleep(.3)
        guard.stop("startup_requires_operator")
        if fault == "disconnected":
            driver.poll()
            incident = guard.status()["incident_id"]
            b.safety_ack(incident, token)
            data["rearm"] = b.safety_rearm(incident, token)["reason"]
            request("disconnected")
            return
        recover()
        near = rng.uniform(1.7, 2.6)
        driver.place(.3 + near, 0)
        time.sleep(delay)
        driver.snapshot()
        driver.poll()
        request("clear", target=near)
        if guard.status()["latched"]:
            recover()
        if 820 <= seed < 830:
            near = rng.uniform(1.25, 1.45)
            driver.place(.3 + near, 0)
            time.sleep(delay)
            driver.snapshot()
            driver.poll()
            request("near", target=near)
            if guard.status()["latched"]:
                recover()
        driver.place(4, 0)
        driver.snapshot()
        driver.poll()
        def clean_control():
            if guard.status()["current_risk"] is not None:
                driver.poll()
                return False
            return True
        wait(clean_control)
        control = asdict(b._get_safety_sample())
        withheld = driver.snapshot()
        channels = (b.LIDAR_TOPIC, b.LOWER_TOPIC, b.NAVCAM_TOPIC, b.DEPTH_TOPIC)
        replace = {t: withheld[t] for t in channels}
        driver.place(x, y)
        time.sleep(delay)
        driver.snapshot()
        fresh = driver.poll(replace)
        original = [min(fresh[t][1].ranges) for t in channels[:2]]
        require(all(0 < v < 1 for v in original), "fixture not observed")
        request("novel_all", original=original, control=control)
        if fault == "blind":
            return
        if seed in range(830, 840):
            if guard.status()["latched"]:
                recover()
            driver.poll()
            start = len(driver.commands)
            marker = {}
            def intrude():
                wait(lambda: any(m[1] > 0 for m in driver.commands[start:]))
                time.sleep(.36)
                marker["requested"] = time.monotonic()
                driver.place(x, y)
                marker["returned"] = time.monotonic()
            worker = threading.Thread(target=intrude)
            worker.start()
            request("intrusion", .12, 2., intrusion=marker)
            worker.join(5)
            require("returned" in marker, "intrusion failed")
            time.sleep(.75)
            data["odom"] = [point for point in driver.odom if point[0] >= driver.commands[start][0] - .25]
        if seed in range(840, 845):
            if guard.status()["latched"]:
                recover()
            driver.poll()
            # Stall the requesting process between renewals. The downstream worker stays live.
            def stall(seconds):
                time.sleep(.35 if seconds >= .09 else seconds)
            with patch.object(guard, "_sleep", stall):
                request("stalled", .08, .8)
    finally:
        data["commands"] = driver.commands
        data["events"] = guard.events()
        data["monitor"] = link.call("events")["events"]
        require([[x, z] for _, x, z in data["commands"]] ==
                [[event["speed"], 0] for event in data["monitor"] if event["ok"]], "observer mismatch")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("seed", type=int)
    parser.add_argument("--fault", choices=["none", "disconnected", "blind"], default="none")
    args = parser.parse_args()
    require(not args.output.exists(), "preserve prior run")
    os.environ.update(GZ_PARTITION="v7_"+secrets.token_hex(16), GZ_IP="127.0.0.1")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    data = dict(environment="Gazebo", seed=args.seed, fault=args.fault, complete=False, cases=[])
    files = ["bridge/guard_v7.py", "bridge/safety_supervisor.py", "bridge/sensor_bridge.py",
             "scripts/trial_v7.py", "scripts/world_v7.py", "simulation/models/perseverance/model.sdf",
             "simulation/worlds/mars_terrain.sdf"]
    data["sha256"] = {f: hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files}
    try:
        with ExitStack() as stack:
            folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            world = build(folder, args.seed, args.fault)
            if args.seed >= 900:
                from home_v7 import apartment
                apartment(folder, world)
                data["sha256"]["scripts/home_v7.py"] = hashlib.sha256((ROOT/"scripts/home_v7.py").read_bytes()).hexdigest()
            data["world_sha256"] = hashlib.sha256(world.read_bytes()).hexdigest()
            data["model_sha256"] = hashlib.sha256((folder/"perseverance/model.sdf").read_bytes()).hexdigest()
            os.environ["GZ_SIM_RESOURCE_PATH"] = str(folder)
            sim = stack.enter_context(process("gz","sim","-s","-r","--headless-rendering",str(world),
                                              stdout=subprocess.DEVNULL))
            exercise(stack, data, args.seed, args.fault)
            require(sim.poll() is None, "server exited")
            data["complete"] = True
    finally:
        args.output.write_text(json.dumps(data,allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
