"""Exercise auxiliary camera publishers before handoff in a private Gazebo world."""

import base64
import hashlib
import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import world_v14, tagged_v14

SIZES = {
    "hazcam_front": (640, 480, 4),
    "hazcam_rear": (640, 480, 4),
    "mastcam": (1600, 1200, 3),
}


def prime(stack, d, link):
    # The physics observer can reference a cloud from before trial_v13 starts.
    # Record those raw bytes separately, without supplying control inputs.
    from gz.transport13 import Node
    from gz.msgs10.image_pb2 import Image
    from bridge.perception_v12 import TOPIC
    from scripts.trial_v13 import run

    recorder = Node()
    lock = threading.Lock()
    images = {}

    def depth(msg):
        stamp = msg.header.stamp
        with lock:
            images[stamp.sec * 10**9 + stamp.nsec] = msg.data

    if not recorder.subscribe(Image, TOPIC, depth):
        raise RuntimeError("startup depth recorder")
    try:
        warmup(d)
        run(stack, d, link)
    finally:
        recorder.unsubscribe(TOPIC)
        with lock:
            add_frames(d, images)


def add_frames(d, images):
    frames = d.setdefault("frames", {})
    for sample in d.get("samples", []):
        cloud = sample.get("cloud")
        if cloud and cloud["digest"] not in frames:
            raw = images.get(cloud["stamp"])
            if raw and hashlib.sha256(raw).hexdigest() == cloud["digest"]:
                frames[cloud["digest"]] = base64.b64encode(raw).decode("ascii")


def warmup(d):
    from gz.transport13 import Node
    from gz.msgs10.image_pb2 import Image

    node = Node()
    frames = {}
    d["startup_frames"] = frames
    ready = threading.Event()
    lock = threading.Lock()

    def receiver(name):
        def capture(msg):
            with lock:
                if name in frames:
                    return
                x, y, b = SIZES[name]
                if (msg.width, msg.height, len(msg.data)) != (x, y, x * y * b):
                    return
                frames[name] = [x, y, hashlib.sha256(msg.data).hexdigest()]
                if len(frames) == len(SIZES):
                    ready.set()

        return capture

    topics = []
    try:
        for key in SIZES:
            topic = "/rover/" + key
            if not node.subscribe(Image, topic, receiver(key)):
                raise RuntimeError("camera subscription")
            topics.append(topic)
        if not ready.wait(15):
            raise RuntimeError("timeout: auxiliary camera")
    finally:
        for topic in topics:
            node.unsubscribe(topic)


if __name__ == "__main__":
    from loss_v11 import record

    output, name = sys.argv[1:]
    spec = tagged_v14 if name.startswith("tag_") else world_v14
    d = dict(dict(spec.scenarios())[name], name=name, primed=True, startup_depth=True)
    os.environ.update(HERMES_FAN_SEED=str(d["seed"]), HERMES_FAN_LOSS="0")
    record(Path(output), d, spec.SOURCES + ["scripts/primed_v15.py"], spec.world, prime)
