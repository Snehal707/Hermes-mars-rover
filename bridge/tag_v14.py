"""Cooperative ranging for a separately instrumented hazard. Only accepts distances."""

import math
import threading
import time

from bridge.geometry_v11 import HULLS, FLOOR, MARGIN
from bridge.server_v14 import OpticalDrive

TOPIC = "/v14/paired_range"
ERROR = 0.02
HALF_TARGET = 0.225
HEIGHT_ERROR = 0.05


def threshold(profile, speed, downhill):
    if not (0 <= speed <= 1 and 0 <= downhill <= 1):
        raise ValueError("invalid state")
    forward = FLOOR + MARGIN + 0.4 * speed + speed**2 * (1 + downhill) / 0.5
    # A scalar range gives no bearing. Include the whole protected rectangle,
    # fixture half-width and mounting uncertainty in the stopping radius.
    return math.hypot(forward, HULLS[profile][1] + HALF_TARGET, HEIGHT_ERROR) + ERROR


def risk(frame, profile, sim, now, speed, downhill):
    if not isinstance(frame, dict):
        return "tag_missing"
    if (
        type(frame.get("stamp")) is not int
        or frame["stamp"] <= 0
        or type(frame.get("metres")) not in (int, float)
        or not 0 <= frame["metres"] <= 10
        or type(frame.get("received")) not in (int, float)
    ):
        return "tag_invalid"
    if not (
        0 <= now - frame["received"] <= 0.30
        and -0.005 <= sim - frame["stamp"] / 1e9 <= 0.10
    ):
        return "tag_stale"
    if frame["metres"] <= threshold(profile, speed, downhill):
        return "tag_range"


class TaggedDrive(OpticalDrive):
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.double_pb2 import Double

        self.tag_lock = threading.Lock()
        self.latest_tag = None
        self.last_tag = 0
        super().configure(entity, sdf, ecm, event_mgr)
        if not self.node.subscribe(Double, TOPIC, self.receive_tag):
            raise RuntimeError("tag subscription")

    def receive_tag(self, msg):
        with self.tag_lock:
            self.latest_tag = None
            t = msg.header.stamp
            ns = t.sec * 10**9 + t.nsec
            if ns > self.last_tag and 0 <= t.nsec < 10**9 and math.isfinite(msg.data):
                self.latest_tag = dict(
                    stamp=ns, received=time.monotonic(), metres=msg.data
                )
                self.last_tag = ns

    def read_tag(self):
        with self.tag_lock:
            return self.latest_tag

    def veto(self, value):
        return super().veto(value) or risk(
            self.read_tag(),
            self.fan.profile,
            self.receipt["sim"],
            time.monotonic(),
            value,
            self.downhill,
        )

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        r = self.receipt
        speed = max(self.target, math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        frame = self.read_tag()
        at = time.monotonic()
        fault = risk(frame, self.fan.profile, sim, at, speed, self.downhill)
        r.update(tag=frame, tag_time=at, tag_fault=fault)
        if fault:
            self.risk = self.risk or fault
            if self.lease.speed:
                self.lease.tripped = True
                self.cause = self.cause or fault

    def shutdown(self):
        if hasattr(self, "node"):
            self.node.unsubscribe(TOPIC)
        super().shutdown()


def get_system():
    return TaggedDrive()
