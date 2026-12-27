"""Simulation-only bounded approach policy for blind intrusions on a tangent plane."""
import math

from bridge.confirmed_v11 import MeasuredSupervisor
from bridge.geometry_v11 import FRESH, FLOOR, MARGIN, REACTION, required
from bridge.perception_v12 import Cloud

# Operational assumption, never inferred from a fixture name or detected object.
# Test the policy both at this limit and outside it.
EARLIEST_GAP = 1.020
MAX_SPEED = .15


def envelope(cloud, now, sim, speed, brake):
    if cloud is None:
        return dict(fault="cloud_missing", cap=0.)
    fault = cloud.fault(now, sim)
    if fault:
        return dict(fault=fault, cap=0.)
    if type(speed) not in (float, int) or not 0 <= speed <= MAX_SPEED or brake not in (.25, .5):
        return dict(fault="invalid_envelope", cap=0.)
    # Reserve more time when the floor reference is partially lost or delayed.
    degraded = cloud.floor < .95 or sim-cloud.stamp/1e9 > .12
    reaction = REACTION + (.15 if degraded else 0.)
    decel = min(.25, brake) * (.5 if degraded else 1.)
    gap = cloud.gap
    available = min(EARLIEST_GAP, gap if gap is not None else math.inf)
    room = max(0., available-FLOOR-MARGIN)
    vmax = math.sqrt((decel*reaction)**2+2*decel*room)-decel*reaction
    cap = min(MAX_SPEED, math.floor(vmax*1000)/1000)
    limit = max(required(speed,brake), FLOOR+MARGIN+speed*reaction+speed**2/(2*decel))
    if gap is not None and gap <= limit:
        fault = "depth_corridor"
    elif speed > cap or limit >= EARLIEST_GAP:
        fault = "speed_reserve"
    return dict(fault=fault, cap=cap, limit=limit, degraded=degraded, gap=gap)


def check(row, now, planned, brake):
    try:
        if not row or row.get("cloud") is None:
            return "cloud_missing"
        if row["adaptive_fault"] is not None:
            return row["adaptive_fault"] or "adaptive_invalid"
        if not 0 <= now-row["at"] <= FRESH or not 0 <= planned <= MAX_SPEED:
            return "adaptive_invalid"
        speed = max(planned, row["target"], math.hypot(row["vx"],row["vy"]), *map(abs,row["wheels"]))
        result = envelope(Cloud(**row["cloud"]), now, row["sim"], speed, brake)
        if result["fault"]:
            return result["fault"]
        if row["gap"] is not None and row["gap"] <= result["limit"]:
            return "braking_boundary"
    except (KeyError, TypeError, ValueError, OverflowError):
        return "adaptive_invalid"
    return None


class AdaptiveSupervisor(MeasuredSupervisor):
    def _risk(self, sample, now):
        prior = super()._risk(sample, now)
        row = self.last_measurement
        if row and row.get("adaptive_fault"):
            return row["adaptive_fault"]
        if prior and prior != "drive_not_prepared":
            return prior
        # Preflight vetoes leave no prepared ticket. Show the actual adaptive reason.
        return check(row, self._clock(), self.planned_speed, self.brake) or prior
