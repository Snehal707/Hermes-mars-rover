"""Portable, fail-closed straight-line motion permit. No simulator or AI imports."""

from dataclasses import dataclass
from math import isfinite


def number(v, low, high):
    return type(v) in (int, float) and low <= v <= high and isfinite(v)


@dataclass(frozen=True)
class Limits:
    half_width: float
    brake: float
    speed: float = 0.025
    latency: float = 0.25

    def __post_init__(self):
        if not (
            number(self.half_width, 0.1, 3)
            and number(self.brake, 0.125, 0.25)
            and number(self.speed, 0.001, 0.025)
            and number(self.latency, 0.25, 1)
        ):
            raise ValueError("outside bench envelope")


@dataclass(frozen=True)
class Observation:
    """One tracked target. x = face clearance, y = signed center offset, m."""

    stamp: float
    x: float
    y: float
    radius: float


@dataclass(frozen=True)
class Packet:
    now: float
    heartbeat: float
    primary_stamp: float
    primary_clear: bool
    track: Observation
    speed: float
    emergency: bool = False


@dataclass(frozen=True)
class Permit:
    speed: float
    reason: str


def assessment(limits, track, previous, age, *, forecast=True):
    """Compare reactive and swept-path bounds. Assumes one associated target."""
    speed = limits.speed
    horizon = age + limits.latency + speed / limits.brake
    reserve = 1.02 + speed * (age + limits.latency) + speed**2 / (2 * limits.brake)
    dx = dy = 0.0
    if forecast:
        dt = track.stamp - previous.stamp
        dx = (track.x - previous.x) / dt
        dy = (track.y - previous.y) / dt
        if abs(dx) > 5 or abs(dy) > 5:
            return "discontinuity"
    near, far = sorted((track.y, track.y + dy * horizon))
    corridor = limits.half_width + track.radius + 0.02
    if near <= corridor and far >= -corridor:
        if track.x + min(0, dx) * horizon <= reserve:
            return (
                "range"
                if track.x <= reserve and abs(track.y) <= corridor
                else "predicted"
            )
    return None


class Supervisor:
    """Call on every control tick, including while idle. Stop output on missing tick.
    issue a fresh request edge after rearm. The caller authenticates operator actions.
    """

    def __init__(self, limits: Limits):
        if type(limits) is not Limits:
            raise TypeError("Limits required")
        self.limits = limits
        self._prior = self._last = None
        self._clock = self._primary = self._beat = -1.0
        self._lock = None
        self._ack = False
        self._fresh_request = True
        self._moving = False

    def stop(self, reason="emergency"):
        self._lock = reason
        self._ack = False
        self._moving = False
        self._fresh_request = True
        return Permit(0.0, reason)

    def acknowledge(self, *, operator: bool):
        self._ack = operator is True and self._lock is not None
        return self._ack

    def _check(self, p):
        if type(p) is not Packet or p.emergency is not False:
            return "emergency"
        o = p.track
        if not (
            type(o) is Observation
            and number(p.now, 0, 1e10)
            and p.now > self._clock
            and number(p.speed, -0.001, self.limits.speed + 0.002)
            and number(p.heartbeat, max(0, self._beat, p.now - 0.1), p.now)
            and number(p.primary_stamp, max(0, self._primary, p.now - 0.1), p.now)
            and number(o.stamp, max(0, p.now - 0.1), p.now)
            and number(o.x, 0, 10)
            and number(o.y, -10, 10)
            and number(o.radius, 0.01, 2)
        ):
            return "invalid_or_stale"
        if self._moving and p.now - self._clock > 0.05:
            return "control_gap"
        self._clock, self._primary, self._beat = p.now, p.primary_stamp, p.heartbeat
        if self._last and (
            o.stamp < self._last.stamp
            or o.stamp == self._last.stamp
            and o != self._last
        ):
            return "replay"
        if o != self._last:
            self._prior, self._last = self._last, o
        if p.primary_clear is not True:
            return "primary"
        if self._prior is None or not 0.004 <= o.stamp - self._prior.stamp <= 0.1:
            return "acquiring"
        return assessment(self.limits, o, self._prior, p.now - o.stamp)

    def tick(self, p: Packet, drive: bool) -> Permit:
        fault = self._check(p)
        if fault and (fault != "acquiring" or drive is not False or self._moving):
            return self.stop(fault)
        if self._lock:
            return Permit(0.0, "latched")
        if drive is False:
            self._moving = False
            self._fresh_request = False
            return Permit(0.0, "idle")
        if drive is not True or self._fresh_request:
            return self.stop("request")
        self._moving = True
        return Permit(self.limits.speed, "drive")

    def rearm(
        self, p: Packet, *, operator: bool, rest_confirmed: bool, scene_verified: bool
    ) -> bool:
        """Separate trusted action. Confirmation must come from outside the planner."""
        if not (
            operator is True
            and self._ack
            and rest_confirmed is True
            and scene_verified is True
        ):
            return False
        if self._check(p) or abs(p.speed) > 0.001:
            self._ack = False
            return False
        self._lock = None
        self._ack = False
        self._fresh_request = True
        return True
