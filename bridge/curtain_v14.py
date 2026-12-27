"""Additional optical stop channel. Consumes only time-stamped LaserScan returns.

A known far screen provides a positive return in every angular bin. Missing
coverage is a veto. No model IDs, collision shapes or pose queries are inputs.
"""

import math
import threading
import time

from bridge.geometry_v11 import FLOOR, HULLS, MARGIN

TOPIC = "/v14/curtain"
FRAME = "perseverance::base_link::curtain"
N = 121
ANGLE = 1.12
COS = tuple(math.cos(-ANGLE + i * 2 * ANGLE / (N - 1)) for i in range(N))
SIN = tuple(math.sin(-ANGLE + i * 2 * ANGLE / (N - 1)) for i in range(N))


def decode(msg, previous, now):
    stamp = msg.header.stamp
    ns = stamp.sec * 10**9 + stamp.nsec
    if not (
        0 <= stamp.nsec < 10**9
        and ns > previous
        and msg.frame == FRAME
        and (msg.count, msg.vertical_count, len(msg.ranges)) == (N, 1, N)
        and all(
            math.isclose(a, b, abs_tol=1e-6)
            for a, b in (
                (msg.range_min, 0.02),
                (msg.range_max, 10),
                (msg.angle_min, -ANGLE),
                (msg.angle_max, ANGLE),
                (msg.angle_step, 2 * ANGLE / (N - 1)),
            )
        )
    ):
        raise ValueError("scan timing or calibration")
    return dict(
        stamp=ns,
        received=now,
        ranges=[r if math.isfinite(r) else None for r in msg.ranges],
    )


def measure(profile, scan):
    if not scan or type(scan.get("stamp")) is not int or scan["stamp"] <= 0:
        return None
    rays = scan.get("ranges")
    if not isinstance(rays, list) or len(rays) != N:
        return None
    half = HULLS[profile][1]
    gap = math.inf
    for r, c, s in zip(rays, COS, SIN, strict=True):
        if type(r) not in (int, float) or not 0.02 <= r <= 10 or r * c > 3.60:
            return None
        # Include a beam of uncertainty and 2 cm along the ray. Ignore
        # the 1 cm front offset in the conservative direction.
        if abs(r * s) <= half + 0.02 + r * 2 * ANGLE / (N - 1):
            gap = min(gap, max(0.0, r * c - 0.02))
    return gap if math.isfinite(gap) else None


def assess(scan, gap, sim, now, speed, downhill):
    if gap is None or not scan or not 0 <= gap <= 3.60:
        return "curtain_invalid"
    if not (
        type(scan.get("received")) in (float, int)
        and 0 <= now - scan["received"] <= 0.30
        and -0.005 <= sim - scan["stamp"] / 1e9 <= 0.15
    ):
        return "curtain_stale"
    if not (0 <= speed <= 1 and 0 <= downhill <= 1):
        return "curtain_state"
    if gap <= FLOOR + MARGIN + 0.4 * speed + speed**2 * (1 + downhill) / 0.5:
        return "curtain_range"
    return None


class Curtain:
    def __init__(self, profile):
        from gz.transport13 import Node
        from gz.msgs10.laserscan_pb2 import LaserScan

        self.profile = profile
        self.lock = threading.Lock()
        self.previous = 0
        self.latest = (None, None)
        self.node = Node()
        if not self.node.subscribe(LaserScan, TOPIC, self.receive):
            raise RuntimeError("curtain unavailable")

    def receive(self, msg):
        with self.lock:
            self.latest = (None, None)
            try:
                frame = decode(msg, self.previous, time.monotonic())
                self.previous = frame["stamp"]
                self.latest = frame, measure(self.profile, frame)
            except (AttributeError, TypeError, ValueError, OverflowError):
                return

    def read(self):
        with self.lock:
            return self.latest

    def close(self):
        self.node.unsubscribe(TOPIC)
