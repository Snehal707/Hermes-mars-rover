"""Experimental veto for the straight, level Gazebo lane only."""

import math
import os
from bridge.echo_v15 import EchoDrive

# Exploratory tolerance for a nearer collision surface than the passive return.
# The rays and collision query have different fields of view. This is not a
# calibrated sensor error bound or an estimate of the real obstacle range.
TOLERANCE_M = 0.10


def discrepancy(gap, echo):
    distance = echo.get("metres") if isinstance(echo, dict) else None
    if (
        not all(
            type(x) in (float, int) and math.isfinite(x) and x >= 0
            for x in (gap, distance)
        )
        or distance > 6
    ):
        return "comparison_unavailable"
    if gap + TOLERANCE_M < distance:
        return "nearer_geometry"


class CrosscheckDrive(EchoDrive):
    def veto(self, value):
        return super().veto(value) or discrepancy(
            self.receipt.get("gap"), self.read_echo()
        )

    def sample(self, ecm, sim):
        super().sample(ecm, sim)
        r = self.receipt
        fault = discrepancy(r["gap"], r["echo"])
        r["comparison_fault"] = fault
        if fault:
            self.risk = self.risk or fault
            if self.lease.speed:
                self.lease.tripped = True
                self.cause = self.cause or fault


def get_system():
    if os.getenv("GZ_IP") != "127.0.0.1" or not os.getenv(
        "GZ_PARTITION", ""
    ).startswith("verified_"):
        raise RuntimeError("private simulation only")
    return CrosscheckDrive()
