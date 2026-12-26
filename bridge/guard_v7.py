"""Simulation-only monitored forward drive. No simulator fixture data enters this process."""
from collections import deque
from dataclasses import asdict, dataclass
import math
import multiprocessing
import threading
import time

from bridge.safety_supervisor import MIN_CLEARANCE_M, SafetySupervisor

ACTUATOR = "/v7/drive"
SCANNER = "/v7/proximity"
MAX_AGE = .50
LEASE = .150
EARLY_STOP = .006
MAX_SPEED = .15


@dataclass(frozen=True)
class Observation:
    stamp: int = 0
    received: float = 0
    minimum: float | None = None

    def risk(self, now):
        if not self.stamp or self.minimum is None or not math.isfinite(self.minimum):
            return "proximity_invalid"
        if not 0 <= now - self.received <= MAX_AGE:
            return "proximity_stale"
        if self.minimum < MIN_CLEARANCE_M:
            return "proximity_obstructed"
        return None


def decode(msg, previous, now):
    """Validate a complete, advancing 81 x 3 scan including the terrain reference row."""
    stamp = msg.header.stamp
    ns = stamp.sec * 10**9 + stamp.nsec
    values = msg.ranges
    if not (0 <= stamp.nsec < 10**9 and ns > previous and
            msg.frame == "perseverance::base_link::proximity" and
            (msg.count, msg.vertical_count, len(values)) == (81, 3, 243) and
            math.isclose(msg.range_min, .05, abs_tol=1e-6) and msg.range_max == 20 and
            all(v == math.inf or .05 <= v <= 20 for v in values) and
            sum(math.isfinite(v) for v in values[:81]) >= 72):
        return Observation(previous, now)
    return Observation(ns, now, min(values))


def authorize(observation, now, speed, angular, deadline):
    if not (0 < speed <= MAX_SPEED and angular == 0 and math.isfinite(deadline)):
        return "outside_forward_profile"
    if deadline - now <= EARLY_STOP:
        return "expired_request"
    return observation.risk(now)


def monitor(pipe):
    """Only this process advertises the isolated model's velocity input."""
    from gz.transport13 import Node
    from gz.msgs10.laserscan_pb2 import LaserScan
    from gz.msgs10.twist_pb2 import Twist

    node = Node()
    publisher = node.advertise(ACTUATOR, Twist)
    scan = Observation()
    lock = threading.Lock()
    events = deque(maxlen=4096)
    deadline = None
    fault = None
    locked = True
    pending = None

    def receive(msg):
        nonlocal scan, pending
        with lock:
            try:
                scan = decode(msg, scan.stamp, time.monotonic())
            except Exception:
                scan = Observation(scan.stamp, time.monotonic())
            if deadline is not None and pending is None and scan.risk(time.monotonic()):
                pending = scan

    node.subscribe(LaserScan, SCANNER, receive)

    def publish(speed, reason, observation):
        msg = Twist()
        msg.linear.x = speed
        msg.angular.z = 0
        start = time.monotonic()
        ok = publisher.publish(msg)
        events.append(dict(at=start, returned=time.monotonic(), speed=speed, reason=reason,
                           ok=ok, scan=asdict(observation)))
        if not ok:
            raise RuntimeError("drive transport refused command")

    def check():
        nonlocal deadline, fault, locked, pending
        now = time.monotonic()
        cause = pending or scan
        risk = cause.risk(now)
        if deadline is not None and (risk or now >= deadline):
            fault = risk or ("lease_expired" if renewal else None)
            locked = bool(fault)
            deadline = None
            pending = None
            publish(0., fault or "duration_elapsed", cause)

    renewal = False
    try:
        while True:
            with lock:
                check()
                timeout = .025 if deadline is None else max(0., min(.002, deadline-time.monotonic()))
            if not pipe.poll(timeout):
                continue
            op, args = pipe.recv()
            with lock:
                check()
                now = time.monotonic()
                reason = None
                if op == "close":
                    break
                if op == "arm":
                    reason = scan.risk(now)
                    if not reason and deadline is None:
                        locked = False
                        fault = None
                    else:
                        reason = reason or "still_moving"
                elif op == "drive":
                    speed, angular, end = args
                    reason = fault or ("monitor_locked" if locked else None)
                    reason = reason or authorize(scan, now, speed, angular, end)
                    if reason:
                        locked = True
                        fault = reason
                        deadline = None
                        publish(0., reason, scan)
                    else:
                        renewal = end > now + LEASE
                        deadline = min(end - EARLY_STOP, now + LEASE)
                        publish(speed, "permitted", scan)
                elif op == "zero":
                    deadline = None
                    pending = None
                    publish(0., "bridge_stop", scan)
                elif op not in ("status", "events"):
                    raise ValueError("unknown operation")
                reply = dict(scan=asdict(scan), fault=fault, locked=locked, reason=reason)
                if op == "events":
                    reply["events"] = list(events)
            pipe.send(reply)
    except EOFError:
        pass
    finally:
        try:
            publish(0., "monitor_exit", scan)
        finally:
            node.unsubscribe(SCANNER)
            pipe.close()


class Link:
    """Private, single-flight IPC. A timeout poisons the link to avoid stale replies."""
    def __init__(self):
        ctx = multiprocessing.get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.worker = ctx.Process(target=monitor, args=(child,))
        self.worker.start()
        child.close()
        self.lock = threading.Lock()

    def call(self, op, *args):
        with self.lock:
            try:
                self.pipe.send((op, args))
                if not self.pipe.poll(5 if op == "events" else .35):
                    raise TimeoutError("proximity monitor timeout")
                return self.pipe.recv()
            except (EOFError, OSError) as exc:
                self.pipe.close()
                raise RuntimeError("monitor unavailable") from exc

    def close(self):
        self.pipe.close()
        self.worker.join(3)
        if self.worker.is_alive():
            raise RuntimeError("monitor did not exit")


class GuardedSupervisor(SafetySupervisor):
    """The original safety gate remains mandatory. A separate process can only veto."""
    def __init__(self, link, source):
        self.link = link
        self.local = threading.local()
        self.last_scan = Observation()
        super().__init__(self._send, source, start_latched=True)

    def _risk(self, sample, now):
        try:
            state = self.link.call("status")
            self.last_scan = Observation(**state["scan"])
        except RuntimeError:
            self.last_scan = Observation()
            return super()._risk(sample, self._clock()) or "monitor_unavailable"
        monitor_fault = None if self._latched else state["fault"] or (
            "monitor_locked" if state["locked"] else None)
        checked = self._clock()
        return super()._risk(sample, checked) or monitor_fault or self.last_scan.risk(checked)

    def _evidence(self, sample):
        return {**super()._evidence(sample), "proximity": asdict(self.last_scan)}

    def _send(self, linear, angular):
        if linear or angular:
            state = self.link.call("drive", linear, angular, self.local.deadline)
            if state["reason"]:
                raise RuntimeError("downstream veto")
        else:
            status = self.link.call("zero")
            if status["fault"] and not self._latched:
                self._latch(status["fault"], self._active)

    def move(self, linear, angular, duration, *, source="unspecified"):
        try:
            self.local.deadline = self._clock() + float(duration)
        except (TypeError, ValueError, OverflowError):
            self.local.deadline = 0
        result = super().move(linear, angular, duration, source=source)
        if result["status"] == "completed" and result["safety"]["latched"]:
            result.update(status="hazard_stop", reason=result["safety"]["reason"])
        return result

    def rearm(self, incident):
        with self._lock:
            result = super().rearm(incident)
            if result["status"] != "rearmed":
                return result
            try:
                reason = self.link.call("arm")["reason"]
            except RuntimeError:
                reason = "monitor_unavailable"
            if reason:
                self._latch(reason, None)
                return dict(status="blocked", reason=reason, safety=self.status())
            return dict(status="rearmed", safety=self.status())
