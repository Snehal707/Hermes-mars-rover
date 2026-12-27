"""Preserve earlier refusals and require a recent fan receipt for every start."""

from bridge.adaptive_v12 import AdaptiveSupervisor
from bridge.ranging_v13 import PERIOD


def fan_fault(row):
    try:
        if not row or not 0 <= row["sim"] - row["fan"]["sim"] <= PERIOD + 0.001:
            return "fan_stale"
        if row["fan"]["lost"] is not False:
            return "fan_missing"
        fault = row["forecast"]["fault"]
        if fault is not None:
            return (
                fault
                if fault in ("predicted_entry", "fan_range", "fan_clock")
                else "fan_invalid"
            )
    except (TypeError, KeyError, ValueError):
        return "fan_invalid"


class PredictiveSupervisor(AdaptiveSupervisor):
    def _risk(self, sample, now):
        prior = super()._risk(sample, now)
        fault = fan_fault(self.last_measurement)
        if prior == "drive_feedback_invalid" and fault:
            return fault
        return prior or fault
