"""Independent receipt check for a substituted mast minimum in the simulation."""
from dataclasses import asdict, dataclass
import math
import threading
import time

from bridge.guard_v7 import GuardedSupervisor, MAX_AGE
from bridge.safety_supervisor import MIN_CLEARANCE_M


@dataclass(frozen=True)
class Receipt:
    stamp: tuple
    minimum: float | None
    received: float


def validate(msg, now):
    stamp = msg.header.stamp
    key = (stamp.sec, stamp.nsec)
    rays = msg.ranges
    ok = (key > (0, 0) and 0 <= stamp.nsec < 10**9 and
          msg.frame == "perseverance::base_link::supercam_lidar" and
          (msg.count, msg.vertical_count, len(rays)) == (360, 16, 5760) and
          msg.range_max == 100 and math.isclose(msg.range_min, .1, abs_tol=1e-6) and
          all(r == math.inf or 0 <= r <= 100 for r in rays) and any(math.isfinite(r) for r in rays))
    return Receipt(key, min(rays) if ok else None, now)


def assess(sample, matched, latest, now):
    if not matched or not latest or tuple(sample.lidar_stamp or ()) != tuple(matched.stamp):
        return "witness_missing"
    if any(r.minimum is None or not math.isfinite(r.minimum) for r in (matched, latest)):
        return "witness_invalid"
    if not 0 <= now - latest.received <= MAX_AGE:
        return "witness_stale"
    if matched.minimum != sample.lidar_min_m:
        return "witness_disagreement"
    if min(latest.minimum, matched.minimum) < MIN_CLEARANCE_M:
        return "witness_obstructed"
    return None


class Witness:
    """A bounded second subscription. No access to models, poses or scenario labels."""
    def __init__(self, topic):
        from gz.transport13 import Node
        from gz.msgs10.laserscan_pb2 import LaserScan
        self.node = Node()
        self.topic = topic
        self.lock = threading.Lock()
        self.history = {}
        self.latest = None
        if not self.node.subscribe(LaserScan, topic, self.receive):
            raise RuntimeError("Failed to start witness")

    def receive(self, msg):
        with self.lock:
            now = time.monotonic()
            try:
                row = validate(msg, now)
            except Exception:
                self.latest = Receipt((0, 0), None, now)
                return
            if self.history and row.stamp <= next(reversed(self.history)):
                self.latest = Receipt(row.stamp, None, now)
                return
            self.latest = self.history[row.stamp] = row
            if len(self.history) > 64:
                del self.history[next(iter(self.history))]

    def snapshot(self, stamp):
        with self.lock:
            return self.history.get(stamp), self.latest

    def close(self):
        self.node.unsubscribe(self.topic)


class WitnessedSupervisor(GuardedSupervisor):
    def __init__(self, link, source, witness):
        self.witness = witness
        self.proof = {}
        super().__init__(link, source)

    def _risk(self, sample, now):
        primary = super()._risk(sample, now)
        matched, latest = self.witness.snapshot(sample.lidar_stamp)
        checked = self._clock()
        risk = assess(sample, matched, latest, checked)
        self.proof = dict(matched=asdict(matched) if matched else None,
                          latest=asdict(latest) if latest else None, checked=checked, risk=risk)
        return primary or risk

    def _evidence(self, sample):
        data = super()._evidence(sample)
        age = self._clock() - self.last_scan.received
        data["proximity"]["age_s"] = age if self.last_scan.received else None
        return dict(data, witness=self.proof)
