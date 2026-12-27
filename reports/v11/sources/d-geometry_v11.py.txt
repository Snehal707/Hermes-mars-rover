"""Straight-line, level-ground test envelope. SI units throughout."""
import math

from bridge.safety_supervisor import MIN_CLEARANCE_M

FLOOR = MIN_CLEARANCE_M
# Forward reach, lateral half-width and top in the level test scene.
HULLS = {"rover": (2.4, 1.4, 2.8), "vacuum": (.17725, .20, .12)}
REST_SAMPLES = 4
REACTION = .25
MARGIN = .01
FRESH = .15
FEEDBACK = "/v11/measured"
PREPARE = "/v11/prepare"


def required(speed, brake):
    if not math.isfinite(speed) or speed < 0 or brake not in (.25, .5):
        raise ValueError("invalid braking parameters")
    return FLOOR + MARGIN + speed*REACTION + speed**2/(2*brake)


def clearance(boxes, front, half_width, height):
    """Conservative projections of other collision shapes in the drive frame."""
    if not all(math.isfinite(x) and x > 0 for x in (front, half_width, height)):
        raise ValueError("invalid hull")
    nearest = None
    for lo, hi in boxes:
        if (len(lo) != 3 or len(hi) != 3 or not all(math.isfinite(x) for x in (*lo, *hi))
                or any(l >= h for l, h in zip(lo, hi))):
            raise ValueError("invalid collision bounds")
        if hi[2] <= 0 or lo[2] > height or hi[0] < -front:
            continue
        if lo[1] > half_width or hi[1] < -half_width:
            continue
        gap = max(0., lo[0]-front)
        nearest = gap if nearest is None else min(nearest, gap)
    return nearest
