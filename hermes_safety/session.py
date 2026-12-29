"""Simulation integration boundary. Use an independent expiring drive downstream."""

from dataclasses import dataclass
from typing import Protocol

from . import Limits, Packet, Permit, Supervisor, number


class Drive(Protocol):
    """No automatic renewal. Enforce expiry even when the caller dies."""

    def replace(self, permit: Permit, expires_at: float) -> bool: ...
    def stop(self) -> None: ...
    def at_rest(self) -> bool: ...


class Operator(Protocol):
    def authorized(self, action: str, incident: int) -> bool: ...
    def scene_clear(self, incident: int) -> bool: ...


@dataclass(frozen=True)
class Profile:
    limits: Limits
    lease_s: float
    wheels: int

    def __post_init__(self):
        if (
            type(self.limits) is not Limits
            or not number(self.lease_s, 0.005, 0.05)
            or type(self.wheels) is not int
            or self.wheels not in (2, 6)
        ):
            raise ValueError("unsupported drive configuration")


def simulation_profile(body: str) -> Profile:
    width, wheels = {"rover": (1.4, 6), "vacuum": (0.20, 2), "cart": (0.205, 2)}[body]
    return Profile(Limits(width, 0.25), 0.05, wheels)


class Session:
    """One trusted scheduler and one tracked target. No planner access to recovery.

    Call at the control frequency, with monotonic time in the drive's clock.
    The drive must discard expired permits and independently verify rest.
    """

    def __init__(self, profile: Profile, drive: Drive, operator: Operator):
        if type(profile) is not Profile:
            raise TypeError("explicit profile required")
        self.guard = Supervisor(profile.limits)
        self.drive, self.operator, self.profile = drive, operator, profile
        self.incident = 0
        self.locked = False
        self.deadline = None
        self._ack_time = None
        self._last_time = -1.0
        self.clearance_stamps = []
        self.stop("startup")

    def stop(self, reason="emergency"):
        permit = self.guard.stop(reason)
        if not self.locked:
            self.incident += 1
        self.locked = True
        self._ack_time = self.deadline = None
        self.clearance_stamps.clear()
        self.drive.stop()
        return permit

    def acknowledge(self, incident):
        if not (self.locked and type(incident) is int and incident == self.incident):
            return False
        try:
            ok = self.guard.acknowledge(
                operator=self.operator.authorized("ack", incident)
            )
            self._ack_time = self._last_time if ok else None
            return ok
        except Exception:
            self.stop("operator_error")
            raise

    def rearm(self, packet, incident):
        if not (
            self.locked
            and type(incident) is int
            and incident == self.incident
            and self._ack_time is not None
        ):
            return False
        try:
            if not (
                type(packet) is Packet
                and number(packet.now, 0, 1e10)
                and self._last_time < packet.now <= self._ack_time + 5
                and packet.now - self._last_time <= self.profile.lease_s
                and len(self.clearance_stamps) == 3
            ):
                self.stop("unconfirmed")
                return False
            self._last_time = packet.now
            ok = self.guard.rearm(
                packet,
                operator=self.operator.authorized("rearm", incident),
                rest_confirmed=self.drive.at_rest(),
                scene_verified=self.operator.scene_clear(incident),
            )
            if not ok:
                self.stop("rearm_denied")
                return False
            self._ack_time = None
            self.locked = False
            return True
        except Exception:
            self.stop("recovery_error")
            raise

    def tick(self, packet, request=False):
        try:
            if (
                type(packet) is not Packet
                or not number(packet.now, 0, 1e10)
                or packet.now <= self._last_time
            ):
                return self.stop("invalid_clock")
            if self.deadline is not None and packet.now >= self.deadline:
                return self.stop("expired")
            if packet.now - self._last_time > self.profile.lease_s:
                self.clearance_stamps.clear()
            self._last_time = packet.now
            permit = self.guard.tick(packet, request)
            if self.locked:
                self.drive.stop()
                if permit.reason != "latched" or request is not False:
                    return self.stop(permit.reason)
                stamps = (packet.primary_stamp, packet.track.stamp)
                if not self.clearance_stamps or all(
                    a > b for a, b in zip(stamps, self.clearance_stamps[-1])
                ):
                    self.clearance_stamps = (self.clearance_stamps + [stamps])[-3:]
                return permit
            if not permit.speed:
                if permit.reason != "idle":
                    return self.stop(permit.reason)
                self.deadline = None
                self.drive.stop()
                return permit
            self.deadline = packet.now + self.profile.lease_s
            if self.drive.replace(permit, self.deadline) is not True:
                return self.stop("no_receipt")
            return permit
        except Exception:
            self.stop("adapter_error")
            raise
