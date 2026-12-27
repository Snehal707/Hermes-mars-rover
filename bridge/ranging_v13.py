"""Horizontal fan approximation for isolated simulations. Shares Gazebo collision shapes.

The sensor returns an axial range, a lateral distance from the centreline and a
local track ID. No fixture labels, plans, rendered images or forward veto inputs.
"""

import math
import random
from bridge.geometry_v11 import HULLS, FLOOR, MARGIN

PERIOD = 0.04
ERROR = 0.004
PROFILES = {"rover": (4.0, 70.0, 0.85), "vacuum": (2.0, 55.0, 0.055)}


def echo(profile, bounds, jitter):
    """Conservatively project the closest box corner onto an ideal fan."""
    front, _, _ = HULLS[profile]
    reach, angle, height = PROFILES[profile]
    lo, hi = bounds
    if not all(map(math.isfinite, (*lo, *hi, jitter))) or abs(jitter) > ERROR:
        raise ValueError("invalid echo")
    if any(a >= b for a, b in zip(lo, hi)):
        raise ValueError("empty bounds")
    if not lo[2] <= height <= hi[2] or hi[0] < front:
        return None
    x, y = max(0.0, lo[0] - front), max(0.0, lo[1], -hi[1])
    if math.hypot(x, y) > reach or y > (hi[0] - front) * math.tan(math.radians(angle)):
        return None
    return [round(max(0.0, x + jitter), 6), round(y, 6)]


def forecast(profile, current, previous, speed, downhill):
    """Extrapolate inward motion through reaction and braking. Never relax v12."""
    if not (math.isfinite(downhill) and 0 <= downhill <= 1 and 0 <= speed <= 1):
        raise ValueError("invalid operating state")
    a = 0.25 / (1 + downhill)
    horizon = 0.4 + speed / a
    limit = FLOOR + MARGIN + 0.4 * speed + speed**2 / (2 * a) + ERROR + 0.000001
    width = HULLS[profile][1]
    result = dict(limit=limit, horizon=horizon, fault=None, track=None)
    if current is None or current["lost"]:
        return dict(result, fault="fan_missing")
    for key, (x, y) in current["returns"].items():
        if not (0 <= x <= 5 and 0 <= y <= 5):
            raise ValueError("bad fan measurement")
        inward = closing = 0.0
        if previous and key in previous["returns"]:
            dt = current["sim"] - previous["sim"]
            if not 0 < dt <= 0.1:
                return dict(result, fault="fan_clock")
            px, py = previous["returns"][key]
            inward = max(0.0, (py - y) / dt)
            closing = max(0.0, (px - x - 2 * ERROR - 0.000001) / dt - speed)
        side = y - width
        if x - closing * horizon <= limit and side <= 0.05 + inward * horizon:
            return dict(
                result,
                fault="predicted_entry" if side > 0.05 else "fan_range",
                track=key,
            )
    return result


class Fan:
    def __init__(self, profile, seed):
        self.profile = profile
        self.random = random.Random(seed)
        self.current = self.previous = None

    def scan(self, drive, ecm, sim, lost):
        from gz.sim8 import Link, Model
        from bridge.server_v11 import bounds

        if self.current and sim - self.current["sim"] < PERIOD - 1e-8:
            return
        readings = {}
        pose = drive.body.world_pose(ecm)
        pending = list(drive.world.models(ecm))
        while pending and not lost:
            mid = pending.pop()
            if mid == drive.robot.entity():
                continue
            model = Model(mid)
            pending.extend(model.models(ecm))
            for eid in model.links(ecm):
                link = Link(eid)
                if link.collision_count(ecm):
                    box = bounds(
                        link.compute_axis_aligned_box(ecm), link.world_pose(ecm), pose
                    )
                    pair = echo(self.profile, box, self.random.uniform(-ERROR, ERROR))
                    if pair:
                        readings[str(eid)] = pair
        self.previous, self.current = (
            self.current,
            dict(sim=sim, returns=readings, lost=lost),
        )
