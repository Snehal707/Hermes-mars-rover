"""Add a local access interlock to the Gazebo drive. Never grants motion."""

import math
import os
import threading
import time

from bridge.array_v15 import ArrayDrive

CHANNEL = "/v15/cell/contacts"
MAX_AGE = 0.15


def status(frame, now):
    if frame is None:
        return "access_missing"
    if (
        not isinstance(frame, dict)
        or type(frame.get("sequence")) is not int
        or not 0 < frame["sequence"] < 2**63
        or any(
            type(x) not in (int, float) or not math.isfinite(x)
            for x in (now, frame.get("issued"), frame.get("received"))
        )
        or type(frame.get("contacts")) is not int
        or not 0 <= frame["contacts"] <= 3
    ):
        return "access_invalid"
    if (
        not 0 < frame["issued"] <= frame["received"] <= now
        or now - frame["issued"] > MAX_AGE
    ):
        return "access_stale"
    if frame["contacts"] in (1, 2):
        return "access_disagreement"
    return "access_open" if frame["contacts"] == 0 else None


class AccessDrive(ArrayDrive):
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.int32_pb2 import Int32

        self.access_lock = threading.Lock()
        self.access = None
        self.watermark = 0
        super().configure(entity, sdf, ecm, event_mgr)
        if not self.node.subscribe(Int32, CHANNEL, self.receive_access):
            raise RuntimeError("access subscription")

    def receive_access(self, msg):
        with self.access_lock:
            self.access = None
            t = msg.header.stamp
            n = t.sec * 10**9 + t.nsec
            if not 0 <= t.nsec < 10**9 or not self.watermark < n < 2**63:
                return
            self.watermark = n
            self.access = {
                "sequence": n,
                "issued": n / 1e9,
                "contacts": msg.data,
                "received": time.monotonic(),
            }

    def read_access(self):
        with self.access_lock:
            return self.access

    def veto(self, value):
        return super().veto(value) or status(self.read_access(), time.monotonic())

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        frame = self.read_access()
        at = time.monotonic()
        reason = status(frame, at)
        self.receipt.update(access=frame, access_time=at, access_fault=reason)
        if reason:
            self.risk = self.risk or reason
            if self.lease.speed:
                self.lease.tripped = True
                self.cause = self.cause or reason

    def shutdown(self):
        if hasattr(self, "node"):
            self.node.unsubscribe(CHANNEL)
        super().shutdown()


def get_system():
    if os.getenv("GZ_IP") != "127.0.0.1" or not os.getenv(
        "GZ_PARTITION", ""
    ).startswith("verified_"):
        raise RuntimeError("private simulation only")
    return AccessDrive()
