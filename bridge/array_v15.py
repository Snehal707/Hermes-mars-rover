"""Additional range veto for the private, instrumented Gazebo lane only."""

import math
import os
import threading
import time

from bridge.crosscheck_v15 import CrosscheckDrive
from bridge.geometry_v11 import FLOOR, MARGIN

TOPIC = "/v15/active/bins"
BEAMS = 33
BIN_M = 0.02
MAX_BIN = 300


def valid_bins(bins):
    return (
        isinstance(bins, list)
        and len(bins) == BEAMS
        and all(type(v) is int and 0 <= v < MAX_BIN for v in bins)
    )


def fault(frame, sim, now, speed, downhill):
    if frame is None:
        return "array_missing"
    if (
        not isinstance(frame, dict)
        or not valid_bins(frame.get("bins"))
        or type(frame.get("stamp")) is not int
        or not 0 < frame["stamp"] < 2**63
        or not all(
            type(v) in (int, float) and math.isfinite(v)
            for v in (frame.get("received"), sim, now, speed, downhill)
        )
        or not 0 <= speed <= 1
        or not 0 <= downhill <= 1
    ):
        return "array_invalid"
    if not (
        0 <= now - frame["received"] <= 0.30
        and -0.005 <= sim - frame["stamp"] / 1e9 <= 0.10
    ):
        return "array_stale"
    reserve = 0.4 * speed + speed**2 * (1 + downhill) / 0.5
    if min(frame["bins"]) * BIN_M <= FLOOR + MARGIN + BIN_M + reserve:
        return "array_range"
    return None


class ArrayDrive(CrosscheckDrive):
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.int32_v_pb2 import Int32_V

        self.array_lock = threading.Lock()
        self.array = None
        self.last_stamp_ns = 0
        super().configure(entity, sdf, ecm, event_mgr)
        if not self.node.subscribe(Int32_V, TOPIC, self.receive_array):
            raise RuntimeError("array subscription")

    def receive_array(self, msg):
        with self.array_lock:
            self.array = None
            t = msg.header.stamp
            stamp = t.sec * 10**9 + t.nsec
            if not 0 <= t.nsec < 10**9 or not self.last_stamp_ns < stamp < 2**63:
                return
            self.last_stamp_ns = stamp
            bins = list(msg.data)
            if valid_bins(bins):
                self.array = {
                    "stamp": stamp,
                    "bins": bins,
                    "received": time.monotonic(),
                }

    def latest_array(self):
        with self.array_lock:
            return self.array

    def veto(self, value):
        return super().veto(value) or fault(
            self.latest_array(),
            self.receipt["sim"],
            time.monotonic(),
            value,
            self.downhill,
        )

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        r = self.receipt
        speed = max(self.target, math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        frame = self.latest_array()
        now = time.monotonic()
        reason = fault(frame, sim, now, speed, self.downhill)
        r.update(array=frame, array_time=now, array_fault=reason)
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
    return ArrayDrive()
