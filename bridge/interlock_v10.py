"""Simulation only. Occupancy is an ideal model-presence sensor, not physical perception."""
from dataclasses import asdict, dataclass
import os
import select
import threading
import time

from bridge.drive_watchdog import DriveWatchdog, Lease
from bridge.guard_v7 import MAX_AGE
from bridge.witness_v8 import WitnessedSupervisor

OCCUPANCY = "/v10/occupancy"


@dataclass(frozen=True)
class Reading:
    stamp: int = 0
    received: float = 0.
    occupied: bool | None = None

    def risk(self, now):
        if self.occupied is None or self.stamp <= 0:
            return "occupancy_missing"
        if not 0 <= now - self.received <= MAX_AGE:
            return "occupancy_stale"
        return "zone_occupied" if self.occupied else None


def decode(msg, previous, now):
    # Discard model names and poses. Every detection counts, regardless of identity.
    try:
        stamp = msg.header.stamp
        ns = stamp.sec * 10**9 + stamp.nsec
        if 0 <= stamp.nsec < 10**9 and ns > previous.stamp and msg.HasField("pose"):
            return Reading(ns, now, bool(len(msg.model)))
    except (AttributeError, ValueError, TypeError):
        pass
    return Reading(previous.stamp, now)


class Occupancy:
    def __init__(self, callback=None):
        from gz.transport13 import Node
        from gz.msgs10.logical_camera_image_pb2 import LogicalCameraImage
        self.lock = threading.Lock()
        self.value = Reading()
        self.callback = callback
        self.node = Node()
        if not self.node.subscribe(LogicalCameraImage, OCCUPANCY, self.receive):
            raise RuntimeError("occupancy subscription unavailable")

    def receive(self, msg):
        with self.lock:
            self.value = decode(msg, self.value, time.monotonic())
            value = self.value
        if self.callback:
            self.callback(value)

    def read(self):
        with self.lock:
            return self.value

    def close(self):
        self.node.unsubscribe(OCCUPANCY)


class ZoneSupervisor(WitnessedSupervisor):
    def __init__(self, link, source, witness, occupancy):
        self.zone = occupancy
        self.last_zone = Reading()
        super().__init__(link, source, witness)

    def _risk(self, sample, now):
        risk = super()._risk(sample, now)
        self.last_zone = self.zone.read()
        return risk or self.last_zone.risk(self._clock())

    def _evidence(self, sample):
        return dict(super()._evidence(sample), occupancy=asdict(self.last_zone))


class SingleStart(Lease):
    """A renewal refreshes the inherited deadline. It cannot actuate a second time."""
    def __init__(self):
        super().__init__()
        self.speed = 0.

    def command(self, now, msg, alive, risk):
        if not alive or (risk and (self.speed or msg.linear.x)):
            self.tripped = True
        value = self.accept(now, msg)
        if value and self.speed:
            if self.speed == value:
                return None
            self.tripped = True
            value = 0.
        self.speed = value
        return value


class ServerInterlock(DriveWatchdog):
    def configure(self, entity, sdf, ecm, event_mgr):
        # This profile requires a local Linux peer. Missing support leaves no publisher.
        self.fd = os.pidfd_open(int(os.environ["HERMES_SIM_MONITOR_PID"]))
        self.poll = select.poll()
        self.poll.register(self.fd, select.POLLIN)
        self.active = False
        self.zone = Occupancy(self.check_zone)
        super().configure(entity, sdf, ecm, event_mgr)
        with self.lock:
            self.lease = SingleStart()
            self.active = True

    def check_zone(self, reading):
        if self.active:
            with self.lock:
                if self.lease.speed and reading.risk(time.monotonic()):
                    self.lease.tripped = True

    def receive(self, msg):
        if not self.active:
            return
        with self.lock:
            now = time.monotonic()
            value = self.lease.command(now, msg, not self.poll.poll(0), self.zone.read().risk(now))
            if value is not None:
                self.send(value)

    def pre_update(self, info, ecm):
        if not self.active:
            return
        with self.lock:
            now = time.monotonic()
            if self.poll.poll(0) or (self.lease.speed and self.zone.read().risk(now)):
                self.lease.tripped = True
            if self.lease.check(now) and now >= self.next_zero:
                self.send(0.)
                self.next_zero = now + .05

    def shutdown(self):
        self.active = False
        if hasattr(self, "node"):
            super().shutdown()
        if hasattr(self, "zone"):
            self.zone.close()
        if hasattr(self, "fd"):
            os.close(self.fd)


def get_system():
    return ServerInterlock()
