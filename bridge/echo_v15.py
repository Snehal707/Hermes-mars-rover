"""Additional veto for a simulated passive range array. No scene or target access."""

import math
import threading
import time

from bridge.geometry_v11 import FLOOR, MARGIN
from bridge.server_v14 import OpticalDrive

TOPIC = "/v15/passive/range"
ERROR = 0.02


def assess(frame, sim, now, speed, downhill):
    if frame is None:
        return "echo_missing"
    if (
        not isinstance(frame, dict)
        or type(frame.get("stamp")) is not int
        or not 0 < frame["stamp"] < 2**63
        or not all(
            type(v) in (int, float) and math.isfinite(v)
            for v in (
                frame.get("metres"),
                frame.get("received"),
                sim,
                now,
                speed,
                downhill,
            )
        )
        or not 0 <= frame["metres"] <= 6
        or not 0 <= speed <= 1
        or not 0 <= downhill <= 1
    ):
        return "echo_invalid"
    if not (
        0 <= now - frame["received"] <= 0.30
        and -0.005 <= sim - frame["stamp"] / 1e9 <= 0.10
    ):
        return "echo_stale"
    if (
        frame["metres"]
        <= FLOOR + MARGIN + ERROR + 0.4 * speed + speed**2 * (1 + downhill) / 0.5
    ):
        return "echo_range"


class EchoVeto:
    def configure(self, entity, sdf, ecm, event_mgr):
        from gz.msgs10.double_pb2 import Double

        self.echo_lock = threading.Lock()
        self.latest_echo = None
        self.last_echo = 0
        super().configure(entity, sdf, ecm, event_mgr)
        if not self.node.subscribe(Double, TOPIC, self.receive_echo):
            raise RuntimeError("missing echo subscription")

    def receive_echo(self, msg):
        with self.echo_lock:
            self.latest_echo = None
            t = msg.header.stamp
            stamp = t.sec * 10**9 + t.nsec
            if (
                0 <= t.nsec < 10**9
                and self.last_echo < stamp < 2**63
                and math.isfinite(msg.data)
                and 0 <= msg.data <= 6
            ):
                self.latest_echo = dict(
                    stamp=stamp, metres=msg.data, received=time.monotonic()
                )
                self.last_echo = stamp

    def read_echo(self):
        with self.echo_lock:
            return self.latest_echo

    def veto(self, value):
        return super().veto(value) or assess(
            self.read_echo(),
            self.receipt["sim"],
            time.monotonic(),
            value,
            self.downhill,
        )

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        r = self.receipt
        speed = max(self.target, math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        frame = self.read_echo()
        now = time.monotonic()
        fault = assess(frame, sim, now, speed, self.downhill)
        r.update(echo=frame, echo_time=now, echo_fault=fault)
        if fault:
            self.risk = self.risk or fault
            if self.lease.speed:
                self.lease.tripped = True
                self.cause = self.cause or fault

    def shutdown(self):
        if hasattr(self, "node"):
            self.node.unsubscribe(TOPIC)
        super().shutdown()


class EchoDrive(EchoVeto, OpticalDrive):
    """Every inherited veto still applies."""


def get_system():
    return EchoDrive()
