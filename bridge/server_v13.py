"""Add a predictive stop to the v12 server. No authority to start or clear a trip."""

import os
from bridge.ranging_v13 import Fan, forecast
from bridge.server_v12 import AdaptiveDrive


class PredictiveDrive(AdaptiveDrive):
    def configure(self, entity, sdf, ecm, event_mgr):
        self.fan = None
        super().configure(entity, sdf, ecm, event_mgr)
        self.fan = Fan(
            "vacuum" if self.vacuum else "rover", int(os.environ["HERMES_FAN_SEED"])
        )
        self.dropout = os.environ["HERMES_FAN_LOSS"] == "1"

    def evaluate_fan(self, speed):
        return forecast(
            self.fan.profile, self.fan.current, self.fan.previous, speed, self.downhill
        )

    def veto(self, value):
        fault = super().veto(value)
        if fault:
            return fault
        if self.fan is None or self.risk or self.receipt.get("fan") is None:
            return "fan_unavailable"
        return self.evaluate_fan(value)["fault"]

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        r = self.receipt
        self.downhill = max(0.0, self.world.gravity(ecm).x())
        self.fan.scan(
            self,
            ecm,
            sim,
            self.dropout and self.phase == "running" and bool(self.moved),
        )
        speed = max(self.target, abs(r["vx"]), *map(abs, r["wheels"]))
        decision = self.evaluate_fan(speed)
        r.update(fan=self.fan.current, forecast=decision, downhill=self.downhill)
        if decision["fault"]:
            self.risk = self.risk or decision["fault"]
            if self.lease.speed:
                self.lease.tripped = True
                self.cause = self.cause or decision["fault"]


def get_system():
    return PredictiveDrive()
