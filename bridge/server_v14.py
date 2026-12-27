"""Gazebo-only additive drive veto. There is no switch to suppress an inherited trip."""

import math
import time

from bridge.curtain_v14 import Curtain, assess
from bridge.server_v13 import PredictiveDrive


class OpticalDrive(PredictiveDrive):
    def configure(self, entity, sdf, ecm, event_mgr):
        self.curtain = None
        super().configure(entity, sdf, ecm, event_mgr)
        self.curtain = Curtain(self.fan.profile)

    def veto(self, value):
        prior = super().veto(value)
        if prior:
            return prior
        if self.curtain is None:
            return "curtain_missing"
        return assess(
            *self.curtain.read(),
            self.receipt["sim"],
            time.monotonic(),
            value,
            self.downhill,
        )

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        r = self.receipt
        frame, gap = self.curtain.read()
        speed = max(self.target, math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        now = time.monotonic()
        fault = assess(frame, gap, sim, now, speed, self.downhill)
        r.update(curtain=frame, curtain_gap=gap, curtain_fault=fault, curtain_time=now)
        if fault:
            self.risk = self.risk or fault
            if self.lease.speed:
                self.lease.tripped = True
                self.cause = self.cause or fault

    def shutdown(self):
        if self.curtain:
            self.curtain.close()
        super().shutdown()


def get_system():
    return OpticalDrive()
