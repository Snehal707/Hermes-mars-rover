"""V10 gate plus fresh, request-correlated server measurements in isolated Gazebo."""
from collections import deque
import json
import math
import secrets
import threading
import time

from bridge.geometry_v11 import FEEDBACK, FRESH, PREPARE, REST_SAMPLES, required
from bridge.interlock_v10 import ZoneSupervisor


def review(r, now, brake):
    try:
        return _review(r, now, brake)
    except (KeyError, TypeError, ValueError, OverflowError):
        return "drive_feedback_invalid"


def _review(r, now, brake):
    if not r or not 0 <= now-r["at"] <= FRESH:
        return "drive_feedback_stale"
    if r["risk"] is not None:
        if r["risk"] in ("geometry_unavailable", "braking_boundary", "chassis_unsettled"):
            return r["risk"]
        return "drive_feedback_invalid"
    if r["tripped"]:
        return "server_trip"
    if (r["tripped"] is not False or not 0 <= r["target"] <= .15 or
            not isinstance(r["request"], str) or not isinstance(r["wheels"], list) or
            r["phase"] not in ("idle", "prepared", "running", "braking", "rest") or
            not isinstance(r["still"], int) or r["still"] < 0 or
            len(r["wheels"]) not in (2, 6) or not all(map(math.isfinite, (
            r["sim"], r["x"], r["y"], r["z"], r["vz"], r["vx"], r["vy"], *r["wheels"], r["target"], r["limit"])))):
        return "drive_feedback_invalid"
    if r["sim"] < .8 or abs(r["vz"]) > .01:
        return "chassis_unsettled"
    speed = max(r["target"], math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
    if r["limit"] != required(speed, brake):
        return "drive_feedback_invalid"
    if r["gap"] is not None and (not math.isfinite(r["gap"]) or r["gap"] <= r["limit"]):
        return "braking_boundary"
    return None


def confirmed(r, key, began, now, brake):
    try:
        return bool(not review(r, now, brake) and key and r["request"] == key
                    and r["phase"] == "rest" and r["still"] >= REST_SAMPLES and r["target"] == 0
                    and began <= r["started"] < r["moved"] < r["zero"] <= r["at"]
                    and max(abs(r["vz"]), math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"])) <= .001)
    except (KeyError, TypeError, ValueError):
        return False


class Feedback:
    def __init__(self):
        from gz.transport13 import Node
        from gz.msgs10.stringmsg_pb2 import StringMsg
        self.node = Node()
        self.message = StringMsg
        self.lock = threading.Lock()
        self.latest = None
        self.invalid = False
        self.rows = deque(maxlen=10000)
        self.publisher = self.node.advertise(PREPARE, StringMsg)
        if not self.node.subscribe(StringMsg, FEEDBACK, self.receive):
            raise RuntimeError("no drive measurements")

    def receive(self, msg):
        with self.lock:
            try:
                r = json.loads(msg.data)
                if not (isinstance(r["seq"], int) and r["seq"] > 0 and
                        math.isfinite(r["at"]) and math.isfinite(r["sim"])):
                    raise ValueError("invalid feedback clock")
                if self.latest and (r["seq"] <= self.latest["seq"] or r["at"] < self.latest["at"]
                                    or r["sim"] <= self.latest["sim"]):
                    self.invalid = True
                    return
                r["received"] = time.monotonic()
                self.rows.append(r)
                self.latest = r
            except (TypeError, KeyError, ValueError, OverflowError):
                self.invalid = True

    def read(self):
        with self.lock:
            return None if self.invalid else self.latest

    def prepare(self, key, speed):
        end = time.monotonic()+.45
        msg = self.message()
        msg.data = json.dumps([key, speed, end])
        if not self.publisher.publish(msg):
            return False
        while time.monotonic() < end:
            r = self.read()
            if r and r["request"] == key and r["phase"] == "prepared":
                return True
            time.sleep(.005)
        return False

    def close(self):
        if self.node is not None:
            self.node.unsubscribe(FEEDBACK)
            self.node = None


class MeasuredSupervisor(ZoneSupervisor):
    def __init__(self, link, source, witness, occupancy, feedback, brake):
        self.feedback = feedback
        self.brake = brake
        self.command_lock = threading.Lock()
        self.prepared = False
        self.last_measurement = self.session = self.attempt = None
        self.planned_speed = 0.
        super().__init__(link, source, witness, occupancy)

    def _risk(self, sample, now):
        prior = super()._risk(sample, now)
        r = self.last_measurement = self.feedback.read()
        fault = prior or review(r, self._clock(), self.brake)
        if fault:
            return fault
        if self._active and self.session:
            if r["gap"] is not None and r["gap"] <= required(self.planned_speed, self.brake):
                return "braking_boundary"
            if (not self.prepared or r["request"] != self.session or r["target"] != self.planned_speed
                    or r["phase"] not in ("prepared", "running")):
                return "drive_not_prepared"
            if self.attempt and self._clock()-self.attempt > .30 and not r["moved"]:
                return "drive_start_unconfirmed"
        return None

    def _evidence(self, sample):
        return dict(super()._evidence(sample), drive=self.last_measurement, ticket=self.session)

    def _event(self, event, request_id=None, **fields):
        if event == "motion_finished" and fields.get("status") == "completed":
            event, fields["status"] = "awaiting_drive", "pending"
        super()._event(event, request_id, **fields)

    def _send(self, linear, angular):
        if linear and not self.attempt:
            self.attempt = self._clock()
        super()._send(linear, angular)

    def move(self, linear, angular, duration, *, source="unspecified"):
        if linear == angular == 0:
            return self.stop()
        if not self.command_lock.acquire(blocking=False):
            return dict(status="blocked", reason="motion_busy", safety=self.status())
        try:
            if (not all(map(math.isfinite, (linear, angular, duration))) or angular != 0
                    or not 0 < linear <= .15 or not 0 < duration <= 2.):
                self.stop("outside_measured_profile")
                return dict(status="blocked", reason="outside_measured_profile", safety=self.status())
            self.attempt = None
            self.session = secrets.token_hex(16)
            self.planned_speed = linear
            began = time.monotonic()
            state = self.status()
            if not state["latched"] and not state["current_risk"]:
                try:
                    self.prepared = self.feedback.prepare(self.session, linear)
                except (OSError, RuntimeError):
                    self.prepared = False
            result = super().move(linear, angular, duration, source=source)
            if result["status"] != "completed":
                return result
            end = self._clock()+3.
            while self._clock() < end:
                row = self.feedback.read()
                if review(row, self._clock(), self.brake) or self._stop_pending.is_set():
                    break
                if row["request"] == self.session and row["phase"] == "rest":
                    break
                time.sleep(.005)
            with self._lock:
                row = self.feedback.read()
                if self._stop_pending.is_set() or not confirmed(row, self.session, began, self._clock(), self.brake):
                    self.stop("drive_completion_unconfirmed")
                    result.update(status="error", reason="drive_completion_unconfirmed")
                # Only the base drive completion is pending. Record the verified outcome once.
                super()._event("motion_finished", result["request_id"], status=result["status"],
                            reason=result["reason"], ticket=self.session, drive=row)
                result.update(safety=self.status(), drive=row, ticket=self.session)
            return result
        finally:
            self.prepared = False
            self.session = self.attempt = None
            self.planned_speed = 0.
            self.command_lock.release()
