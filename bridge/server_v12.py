"""Retain the v11 interlock, adding an independently sampled wide depth veto."""
from dataclasses import asdict
import json
import math
import time

from bridge.adaptive_v12 import envelope
from bridge.perception_v12 import DepthStream
from bridge.server_v11 import MeasuredDrive
from bridge.interlock_v10 import SingleStart
from bridge.geometry_v11 import FRESH


class TracedLease(SingleStart):
    """Keep the v10 command logic and record its first observed failure."""
    def __init__(self):
        super().__init__()
        self.cause = None

    def check(self, now):
        before = self.tripped
        result = super().check(now)
        if not before and result:
            self.cause = "lease_expired"
        return result

    def command(self, now, msg, alive, risk):
        before = self.tripped
        value = super().command(now, msg, alive, risk)
        if not before and self.tripped and not self.cause:
            self.cause = ("monitor_exit" if not alive else risk or "invalid_renewal")
        return value


class AdaptiveDrive(MeasuredDrive):
    def configure(self, entity, sdf, ecm, event_mgr):
        self.depth = None
        self.cause = None
        super().configure(entity, sdf, ecm, event_mgr)
        with self.lock:
            # Never transfer authority or clear a startup trip.
            traced = TracedLease()
            traced.tripped = self.lease.tripped
            self.lease = traced
        self.depth = DepthStream("vacuum" if self.vacuum else "rover")

    def evaluate(self, speed, sim):
        cloud = self.depth.read() if self.depth else None
        at = time.monotonic()
        return cloud, dict(envelope(cloud, at, sim, speed, self.brake), at=at)

    def veto(self, value):
        if "gap" not in self.receipt:
            return "geometry_unavailable"
        _, e = self.evaluate(value,self.receipt["sim"])
        gap = self.receipt["gap"]
        return e["fault"] or ("braking_boundary" if gap is not None and gap <= e["limit"] else None)

    def prepare(self, msg):
        # Preflight only. Re-evaluate at the final downstream send inside its lock.
        try:
            _, speed, _ = json.loads(msg.data)
            with self.lock:
                if type(speed) not in (float,int) or self.veto(speed):
                    return
        except (TypeError,ValueError,OverflowError):
            return
        super().prepare(msg)

    def send(self, value):
        if value:
            fault = self.veto(value)
            if fault:
                self.lease.tripped = True
                self.cause = fault
                value = 0.
        if self.lease.tripped and not self.cause:
            self.cause = (getattr(self.lease, "cause", None) or
                          ("monitor_exit" if self.poll.poll(0) else self.zone.read().risk(time.monotonic())) or
                          ("sample_overdue_at_trip" if time.monotonic()-self.sample_time>FRESH else "interlock_trip"))
        super().send(value)

    def sample(self, ecm, sim):
        super().sample(ecm,sim)
        r = self.receipt
        speed = max(self.target, math.hypot(r["vx"],r["vy"]), *map(abs,r["wheels"]))
        cloud, result = self.evaluate(speed,sim)
        fault = result["fault"]
        if not fault and r["gap"] is not None and r["gap"] <= result["limit"]:
            fault = "braking_boundary"
        if self.lease.speed and (fault or self.risk):
            self.lease.tripped = True
        if self.lease.tripped and not self.cause:
            self.cause = (getattr(self.lease,"cause",None) or self.risk or fault or ("monitor_exit" if self.poll.poll(0) else
                          self.zone.read().risk(time.monotonic())) or "interlock_trip")
        r.update(cloud=asdict(cloud) if cloud else None, envelope=result,
                 adaptive_fault=fault, trip_observation=self.cause)
        if fault:
            self.risk = self.risk or "adaptive_veto"

    def shutdown(self):
        if self.depth:
            self.depth.close()
        super().shutdown()


def get_system():
    return AdaptiveDrive()
