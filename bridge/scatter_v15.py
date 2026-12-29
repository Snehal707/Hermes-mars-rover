"""Additional range veto for the private, instrumented Gazebo lane only."""

import math
import os
import threading
import time

from bridge.array_v15 import ArrayDrive
from bridge.geometry_v11 import FLOOR, MARGIN

TOPIC = "/v15/points/longitudinal"
STEP = 0.01
MAX_BINS = 600
RADIUS = 0.25


def fault(frame, sim, now, speed, downhill):
    if frame is None:
        return "point_missing"
    if (
        not isinstance(frame, dict)
        or type(frame.get("bin")) is not int
        or not 0 <= frame["bin"] < MAX_BINS
        or type(frame.get("stamp")) is not int
        or not 0 < frame["stamp"] < 2**63
        or not all(
            type(v) in (int, float) and math.isfinite(v)
            for v in (frame.get("received"), sim, now, speed, downhill)
        )
        or not 0 <= speed <= 1
        or not 0 <= downhill <= 1
    ):
        return "point_invalid"
    if not (
        0 <= now - frame["received"] <= 0.30
        and -0.005 <= sim - frame["stamp"] / 1e9 <= 0.10
    ):
        return "point_stale"
    reserve = 0.4 * speed + speed**2 * (1 + downhill) / 0.5
    if frame["bin"] * STEP - RADIUS <= FLOOR + MARGIN + STEP + reserve:
        return "point_range"
    return None


class PointDrive(ArrayDrive):
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.int32_pb2 import Int32

        self.point_lock = threading.Lock()
        self.point = None
        self.point_stamp = 0
        super().configure(entity, sdf, ecm, event_mgr)
        if not self.node.subscribe(Int32, TOPIC, self.receive_point):
            raise RuntimeError("point subscription")

    def receive_point(self, msg):
        with self.point_lock:
            self.point = None
            t = msg.header.stamp
            stamp = t.sec * 10**9 + t.nsec
            if not 0 <= t.nsec < 10**9 or not self.point_stamp < stamp < 2**63:
                return
            self.point_stamp = stamp
            self.point = {"stamp": stamp, "bin": msg.data, "received": time.monotonic()}

    def latest_point(self):
        with self.point_lock:
            return self.point

    def veto(self, value):
        return super().veto(value) or fault(
            self.latest_point(),
            self.receipt["sim"],
            time.monotonic(),
            value,
            self.downhill,
        )

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        r = self.receipt
        speed = max(self.target, math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        frame = self.latest_point()
        now = time.monotonic()
        reason = fault(frame, sim, now, speed, self.downhill)
        r.update(point=frame, point_time=now, point_fault=reason)
        if reason:
            self.risk = self.risk or reason
            if self.lease.speed:
                self.lease.tripped = True
                self.cause = self.cause or reason

    def shutdown(self):
        if hasattr(self, "node"):
            self.node.unsubscribe(TOPIC)
        super().shutdown()


def get_system():
    if os.getenv("GZ_IP") != "127.0.0.1" or not os.getenv(
        "GZ_PARTITION", ""
    ).startswith("verified_"):
        raise RuntimeError("private simulation only")
    return PointDrive()
