"""Optional operator-only camera preview, separate from control decisions."""
from base64 import b64encode
from io import BytesIO
import os
from pathlib import Path
import time

from bridge.drive_watchdog import install
from bridge.witness_v8 import Witness, WitnessedSupervisor


def prepare(folder):
    install(folder)
    root = Path(__file__).resolve().parents[1]
    os.environ["PYTHONPATH"] = os.pathsep.join(
        [str(root), *filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))])


class Preview:
    def __init__(self, topic):
        from gz.transport13 import Node
        from gz.msgs10.image_pb2 import Image
        self.topic = topic
        self.node = Node()
        self.frame = None
        self.last = 0.
        if not self.node.subscribe(Image, topic, self.receive):
            raise RuntimeError("camera display unavailable")

    def receive(self, msg):
        from PIL import Image
        now = time.monotonic()
        if now - self.last < .25:
            return
        self.last = now
        if (msg.width, msg.height, msg.step, len(msg.data)) != (1280, 960, 3840, 3686400):
            self.frame = None
            return
        stamp = msg.header.stamp
        key = (stamp.sec, stamp.nsec)
        if key <= (0, 0) or (self.frame and key <= self.frame[0]):
            return
        image = Image.frombytes("RGB", (1280, 960), msg.data)
        buf = BytesIO()
        image.resize((384, 288)).save(buf, "JPEG", quality=76)
        self.frame = key, now, b64encode(buf.getvalue()).decode("ascii")

    def read(self):
        frame = self.frame
        if frame:
            stamp, received, data = frame
            age = time.monotonic() - received
            if 0 <= age <= .75:
                return dict(stamp=stamp, age_s=round(age, 3), jpeg=data)
        return None

    def close(self):
        self.node.unsubscribe(self.topic)


class DisplayGate(WitnessedSupervisor):
    def __init__(self, stack, bridge, link):
        witness = Witness(bridge.LIDAR_TOPIC)
        stack.callback(witness.close)
        self.preview = Preview(bridge.NAVCAM_TOPIC)
        stack.callback(self.preview.close)
        super().__init__(link, bridge._get_safety_sample, witness)

    def status(self):
        return dict(super().status(), preview=self.preview.read())
