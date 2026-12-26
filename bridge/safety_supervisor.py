"""Single-process, fail-closed motion supervisor for the Gazebo rover.

The injected publisher is the commit boundary. This module deliberately has no
Gazebo, network, or third-party dependencies so safety decisions are replayable.
It is not a certified physical emergency-stop controller.
"""
from __future__ import annotations

import base64
import json
import hashlib
import struct
import math
import re
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Callable


ACK_TTL_SEC = 15.0
MAX_LINEAR_MPS = 1.0
MAX_ANGULAR_RAD_S = 0.5
MAX_DURATION_SEC = 30.0
MAX_SENSOR_AGE_SEC = 3.0
MIN_CLEARANCE_M = 1.0
MAX_TILT_RAD = 0.35
STATIONARY_LINEAR_MPS = 0.05
STATIONARY_ANGULAR_RAD_S = 0.05


@dataclass(frozen=True)
class SafetySample:
    """Latest individually validated readings; None means unavailable/invalid."""

    imu_tilt_rad: float | None = None
    imu_at: float | None = None
    lidar_min_m: float | None = None
    lidar_at: float | None = None
    odom_linear_mps: float | None = None
    odom_angular_rad_s: float | None = None
    odom_at: float | None = None
    depth_min_m: float | None = None
    depth_at: float | None = None
    depth_stamp: tuple[int, int] | None = None
    lidar_stamp: tuple[int, int] | None = None
    scan_rejected: bool = False
    lower_min_m: float | None = None
    lower_at: float | None = None
    lower_stamp: tuple[int, int] | None = None
    obscured_columns: int | None = None
    navcam_at: float | None = None
    navcam_stamp: tuple[int, int] | None = None
    low_scan_innovation: bool = False
    navcam_digest: str | None = None
    navcam_repeated: bool = False


# Fixed simulator optics and lighting. This is a veto, never a range estimate.
IMAGE_COLUMNS = 96
MAX_FLAT_RUN = 12


def parse_navcam(raw: str) -> tuple[int, tuple[int, int]] | None:
    frame = decode_navcam(raw)
    return frame[:2] if frame else None


class CameraHistory:
    """Bounded duplicate detection for this model's noisy RGB stream only."""

    def __init__(self):
        self._recent = deque(maxlen=16)

    def repeated(self, digest: str) -> bool:
        if digest in self._recent:
            return True
        self._recent.append(digest)
        return False


def decode_navcam(raw: str) -> tuple[int, tuple[int, int], str] | None:
    """Measure unusually wide, full-height low-contrast areas in the RGB view.

    In the level Mars test scene clear columns span sky and terrain. A close
    opaque surface can erase that transition. A blank frame also inhibits motion.
    """
    try:
        data = json.loads(raw)
        if (data["width"], data["height"], data["step"], data["pixelFormatType"]) != (
                1280, 960, 3840, "RGB_INT8"):
            return None
        header = data["header"]
        frames = [x["value"] for x in header["data"] if x["key"] == "frame_id"]
        if frames != [["perseverance::base_link::navcam_left"]]:
            return None
        stamp = header["stamp"]
        sec, ns = stamp.get("sec", "0"), stamp.get("nsec", 0)
        if not isinstance(sec, str) or not re.fullmatch(r"[0-9]{1,19}", sec):
            return None
        if type(ns) is not int or not 0 <= ns < 1_000_000_000 or not (int(sec) or ns):
            return None
        pixels = base64.b64decode(data["data"], validate=True)
        if len(pixels) != 3840 * 960:
            return None
        run = longest = 0
        for col in range(IMAGE_COLUMNS):
            x = int((col + 0.5) * 1280 / IMAGE_COLUMNS)
            # Average 5 horizontal pixels at each of 16 heights to suppress noise.
            levels = []
            for y in range(7, 960, 63):
                offset = 3840 * y + (x - 2) * 3
                levels.append(sum(pixels[offset:offset + 15]) / 15)
            run = run + 1 if max(levels) - min(levels) < 24 else 0
            longest = max(longest, run)
        return longest, (int(sec), ns), hashlib.sha256(pixels).hexdigest()
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return None


def parse_depth(raw: str) -> tuple[float, tuple[int, int]] | None:
    """Gazebo guard camera only. Validate geometry, optical frame and visibility."""
    try:
        image = json.loads(raw)
        if (image["width"], image["height"], image["step"], image["pixelFormatType"]) != (
                32, 24, 128, "R_FLOAT32"):
            return None
        header = image["header"]
        frames = [x["value"] for x in header["data"] if x["key"] == "frame_id"]
        if frames != [["perseverance::base_link::guard_depth"]]:
            return None
        stamp = header["stamp"]
        sec, ns = stamp.get("sec", "0"), stamp.get("nsec", 0)
        if not isinstance(sec, str) or not re.fullmatch(r"[0-9]{1,19}", sec):
            return None
        if type(ns) is not int or not 0 <= ns < 1_000_000_000 or not (int(sec) or ns):
            return None
        values = struct.unpack("<768f", base64.b64decode(image["data"], validate=True))
        if any(v != math.inf and not 0.05 <= v <= 20 for v in values):
            return None
        # In this mounting the lower quarter should see terrain. Reject a blind frame.
        if sum(math.isfinite(v) for v in values[-192:]) < 144:
            return None
        return min(values), (int(sec), ns)
    except (KeyError, TypeError, ValueError, AttributeError, struct.error, RecursionError):
        return None


def _components(block: str, fields: tuple[str, ...]) -> tuple[float, ...] | None:
    values = []
    for field in fields:
        match = re.search(rf"\b{field}\s*:\s*([^\s,}}]+)", block)
        try:
            value = float(match.group(1)) if match else 0.0
        except ValueError:
            return None
        if not math.isfinite(value):
            return None
        values.append(value)
    return tuple(values)


def parse_imu_tilt(raw: str) -> float | None:
    """Reject missing/malformed/non-unit orientation rather than inventing zero tilt."""
    match = re.search(r"\borientation\s*\{([^}]*)\}", raw or "", re.S)
    if not match or not re.search(r"\b[xyzw]\s*:", match.group(1)):
        return None
    values = _components(match.group(1), ("x", "y", "z", "w"))
    if values is None:
        return None
    x, y, z, w = values
    norm = math.sqrt(x*x + y*y + z*z + w*w)
    if not 0.95 <= norm <= 1.05:
        return None
    x, y = x / norm, y / norm
    return math.acos(max(-1.0, min(1.0, 1 - 2 * (x*x + y*y))))


class ScanHistory:
    """Detect exact replay of a noisy scan, even with a fresh header.

    Only use with the simulated scanner that provides per-ray Gaussian noise.
    This is a bounded equality check, not sensor authentication.
    """

    def __init__(self):
        self._recent = deque(maxlen=16)
        self._previous = None
        self.low_innovation = False

    def accept(self, raw: str, count: int) -> bool:
        self.low_innovation = False
        tokens = re.findall(r"(?m)^ranges:\s*([^\s]+)$", raw)
        if len(tokens) != count:
            return False
        try:
            values = tuple(map(float, tokens))
            payload = struct.pack(f"<{count}d", *values)
        except (ValueError, OverflowError, struct.error):
            return False
        fingerprint = hashlib.sha256(payload).digest()
        if fingerprint in self._recent:
            return False
        # Both simulated scanners specify independent 20 mm Gaussian noise.
        # Count near-identical finite ray pairs without counting empty sky.
        if self._previous is not None:
            comparable = close = 0
            for a, b in zip(values, self._previous):
                if math.isfinite(a) and math.isfinite(b):
                    comparable += 1
                    close += abs(a - b) < 0.005
            self.low_innovation = comparable >= 128 and close >= comparable * 0.90
        self._previous = values
        self._recent.append(fingerprint)
        return True


def parse_lidar_clearance(raw: str, *, expected_count: int | None = None) -> float | None:
    """Conservative all-around minimum from a complete LaserScan range payload.

    Gazebo protobuf text commonly reports repeated `ranges:` fields. Positive
    infinity is a no-return only if the message declares a finite range_max.
    A malformed or explicitly incomplete scan is not clear space.
    """
    raw = raw or ""
    tokens: list[str] = []
    for array in re.finditer(r"\branges?\s*:?\s*\[([^]]*)\]", raw, re.S):
        tokens.extend(re.split(r"[\s,]+", array.group(1).strip()))
    tokens.extend(re.findall(r"\branges?\s*:\s*(?!\[)([^\s,}\[\]]+)", raw))
    tokens = [token for token in tokens if token]
    if not tokens:
        return None
    if expected_count is not None and len(tokens) != expected_count:
        return None
    max_match = re.search(r"\brange_max\s*:\s*([^\s,}]+)", raw)
    try:
        maximum = float(max_match.group(1)) if max_match else None
    except ValueError:
        return None
    if maximum is not None and (not math.isfinite(maximum) or maximum <= 0):
        return None
    count = re.search(r"\bcount\s*:\s*(\d+)", raw)
    vertical_count = re.search(r"\bvertical_count\s*:\s*(\d+)", raw)
    if count:
        if len(count.group(1)) > 8 or (vertical_count and len(vertical_count.group(1)) > 8):
            return None
        expected = int(count.group(1)) * (int(vertical_count.group(1)) if vertical_count else 1)
        if expected <= 0 or len(tokens) != expected:
            return None
    ranges = []
    for token in tokens:
        try:
            value = float(token)
        except ValueError:
            return None
        if value == math.inf and maximum is not None:
            value = maximum
        if not math.isfinite(value) or value < 0:
            return None
        # Zero is not ignored: a return at zero is conservatively obstructed.
        ranges.append(min(value, maximum) if maximum is not None else value)
    return min(ranges)


def parse_lower_scan(raw: str) -> float | None:
    """Validate the forward 121 x 5 scanner. Downward rays must see terrain."""
    if not re.search(r'(?m)^frame: "perseverance::base_link::lower_scan"$', raw):
        return None
    if not re.search(r"(?m)^count: 121$", raw) or not re.search(r"(?m)^vertical_count: 5$", raw):
        return None
    minimum = parse_lidar_clearance(raw, expected_count=605)
    if minimum is None:
        return None
    rays = re.findall(r"(?m)^ranges: ([^\s]+)$", raw)
    try:
        finite = sum(math.isfinite(float(r)) for r in rays[:121])
    except ValueError:
        return None
    if len(rays) != 605 or finite < 100:
        return None
    return minimum


def parse_odom_speed(raw: str) -> tuple[float, float] | None:
    """Read speed magnitudes from explicitly present odometry twist fields."""
    raw = raw or ""
    if not re.search(r"\btwist\s*\{", raw):
        return None
    linear = re.search(r"\blinear\s*\{([^}]*)\}", raw, re.S)
    angular = re.search(r"\bangular\s*\{([^}]*)\}", raw, re.S)
    # Protobuf can omit zero-valued components in otherwise present vectors.
    if not linear or not angular:
        return None
    lv = _components(linear.group(1), ("x", "y", "z"))
    av = _components(angular.group(1), ("x", "y", "z"))
    if lv is None or av is None:
        return None
    return math.sqrt(sum(v*v for v in lv)), math.sqrt(sum(v*v for v in av))


def source_stamp(raw: str) -> tuple[int, int] | None:
    """Extract an optional simulator source timestamp, independent of receipt time."""
    match = re.search(r"\bstamp\s*\{([^}]*)\}", raw or "", re.S)
    if not match:
        return None
    sec = re.search(r"\bsec\s*:\s*(-?\d+)", match.group(1))
    nsec = re.search(r"\bnsec\s*:\s*(\d+)", match.group(1))
    if not (sec or nsec) or (sec and len(sec.group(1)) > 19) or (nsec and len(nsec.group(1)) > 9):
        return None
    seconds = int(sec.group(1)) if sec else 0
    nanoseconds = int(nsec.group(1)) if nsec else 0
    if seconds < 0 or not 0 <= nanoseconds < 1_000_000_000:
        return None
    return seconds, nanoseconds


def accept_sensor_receipt(name: str, raw: str, valid: bool, received_at: float,
                          last_stamps: dict[str, tuple[int, int]]) -> float | None:
    """Require an advancing simulator timestamp; never renew a stuck reading."""
    if not valid:
        return None
    stamp = source_stamp(raw)
    if stamp is None or (name in last_stamps and stamp <= last_stamps[name]):
        return None
    last_stamps[name] = stamp
    return received_at


class SafetySupervisor:
    """Serialize and guard every nonzero publish, with retained stop and rearm.

    The publisher must raise on failure. A successful zero publish is recorded
    separately from a fresh odometry observation of stationary state.
    """

    def __init__(
        self,
        publisher: Callable[[float, float], None],
        sample_source: Callable[[], SafetySample],
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        environment: str = "gazebo",
        start_latched: bool = False,
    ) -> None:
        self._publisher = publisher
        self._sample_source = sample_source
        self._clock = clock
        self._sleep = sleep
        self._environment = environment
        self._lock = threading.RLock()
        self._motion_lock = threading.Lock()
        self._stop_signal_lock = threading.Lock()
        self._stop_pending = threading.Event()
        self._stop_requests = 0
        self._incident: str | None = None
        self._ack_until = 0.0
        self._latched = False
        self._reason: str | None = None
        self._active: str | None = None
        self._storm_active = False
        self._last_zero_at: float | None = None
        self._zero_published = False
        self._events: deque[dict] = deque(maxlen=4096)
        self._sequence = 0
        if start_latched:
            self._latch("startup_requires_operator", None)

    def _event(self, event: str, request_id: str | None = None, **fields) -> None:
        self._sequence += 1
        self._events.append({
            "sequence": self._sequence, "monotonic_seconds": self._clock(),
            "incident_id": self._incident, "event": event, "request_id": request_id, "environment": self._environment,
            **fields,
        })

    def events(self) -> list[dict]:
        with self._lock:
            return [dict(event) for event in self._events]

    def _sample(self) -> SafetySample:
        try:
            sample = self._sample_source()
            return sample if isinstance(sample, SafetySample) else SafetySample()
        except Exception:
            return SafetySample()

    @staticmethod
    def _valid(value: float | None) -> bool:
        return value is not None and math.isfinite(value) and value >= 0

    def _fresh(self, value: float | None, received_at: float | None, now: float) -> bool:
        return self._valid(value) and received_at is not None and math.isfinite(received_at) and 0 <= now - received_at <= MAX_SENSOR_AGE_SEC

    def _sensor_health(self, sample: SafetySample, now: float) -> dict:
        return {
            "navcam": self._fresh(sample.obscured_columns, sample.navcam_at, now),
            "lower": self._fresh(sample.lower_min_m, sample.lower_at, now),
            "depth": self._fresh(sample.depth_min_m, sample.depth_at, now),
            "imu": self._fresh(sample.imu_tilt_rad, sample.imu_at, now),
            "lidar": self._fresh(sample.lidar_min_m, sample.lidar_at, now),
            "odometry": self._fresh(sample.odom_linear_mps, sample.odom_at, now)
            and self._fresh(sample.odom_angular_rad_s, sample.odom_at, now),
        }

    def _risk(self, sample: SafetySample, now: float) -> str | None:
        if self._storm_active:
            return "storm_active"
        if sample.scan_rejected:
            return "lidar_scan_rejected"
        for name, healthy in self._sensor_health(sample, now).items():
            if not healthy:
                return f"{name}_unavailable_or_stale"
        if sample.imu_tilt_rad >= MAX_TILT_RAD:
            return "unsafe_tilt"
        if sample.lidar_min_m < MIN_CLEARANCE_M:
            return "obstacle_inside_clearance"
        if sample.depth_min_m < MIN_CLEARANCE_M:
            return "depth_inside_clearance"
        if sample.lower_min_m < MIN_CLEARANCE_M:
            return "lower_inside_clearance"
        if sample.navcam_repeated:
            return "navcam_frame_replayed"
        if sample.obscured_columns >= MAX_FLAT_RUN:
            return "navcam_view_obscured"
        if sample.low_scan_innovation:
            return "scans_nearly_repeated"
        return None

    def _evidence(self, sample: SafetySample) -> dict:
        def finite(value):
            return value if value is not None and math.isfinite(value) else None
        return {
            "sensor_health": self._sensor_health(sample, self._clock()),
            "navcam_digest": sample.navcam_digest,
            "navcam_repeated": sample.navcam_repeated,
            "obscured_columns": sample.obscured_columns,
            "navcam_stamp": sample.navcam_stamp,
            "navcam_received_at": finite(sample.navcam_at),
            "low_scan_innovation": sample.low_scan_innovation,
            "lower_min_m": finite(sample.lower_min_m),
            "lower_received_at": finite(sample.lower_at),
            "lower_stamp": sample.lower_stamp,
            "depth_min_m": finite(sample.depth_min_m),
            "depth_received_at": finite(sample.depth_at),
            "depth_stamp": sample.depth_stamp,
            "lidar_stamp": sample.lidar_stamp, "scan_rejected": sample.scan_rejected,
            "imu_tilt_rad": finite(sample.imu_tilt_rad),
            "lidar_min_m": finite(sample.lidar_min_m),
            "imu_received_at": finite(sample.imu_at),
            "lidar_received_at": finite(sample.lidar_at),
            "odometry_received_at": finite(sample.odom_at),
        }

    def _stationary(self, sample: SafetySample, now: float) -> bool:
        return bool(
            self._zero_published and self._last_zero_at is not None
            and self._sensor_health(sample, now)["odometry"]
            and sample.odom_at >= self._last_zero_at
            and sample.odom_linear_mps <= STATIONARY_LINEAR_MPS
            and sample.odom_angular_rad_s <= STATIONARY_ANGULAR_RAD_S
        )

    def _recent_events(self, now: float) -> list[dict]:
        """Small, allowlisted operator feed. Never include command text or tokens."""
        rows = []
        for event in reversed(self._events):
            if event["event"] not in ("decision", "stop_requested", "acknowledged", "rearmed",
                                      "rearm_denied", "motion_finished", "publish_error"):
                continue
            fields = ("sequence", "event", "allowed", "reason", "status")
            rows.append({**{k: event[k] for k in fields if k in event},
                         "age_s": round(max(0, now - event["monotonic_seconds"]), 2)})
            if len(rows) == 6:
                break
        return rows

    def status(self) -> dict:
        with self._lock:
            sample = self._sample()
            now = self._clock()
            risk = self._risk(sample, now)
            return {
                "incident_id": self._incident,
                "acknowledged": self._latched and now < self._ack_until,
                "current_risk": risk,
                "ack_remaining_s": max(0, self._ack_until - now) if self._latched else 0,
                "sensor_age_s": {
                    name: round(now - received, 3) if received is not None and math.isfinite(received)
                    and now >= received else None
                    for name, received in (("lidar", sample.lidar_at), ("depth", sample.depth_at),
                        ("lower", sample.lower_at), ("navcam", sample.navcam_at),
                        ("imu", sample.imu_at), ("odometry", sample.odom_at))
                },
                "recent_events": self._recent_events(now),
                "latched": self._latched or self._stop_pending.is_set(),
                "operator_required": self._latched or self._stop_pending.is_set(),
                "reason": self._reason or risk,
                "ready": not self._latched and not self._stop_pending.is_set() and risk is None,
                "motion_active": self._active is not None,
                "storm_active": self._storm_active,
                "zero_command_published": self._zero_published,
                "stationary_observed": self._stationary(sample, now),
                **self._evidence(sample),
            }

    def _latch(self, reason: str, request_id: str | None, *, new_stop: bool = False) -> None:
        self._stop_pending.set()
        if new_stop or not self._latched or reason == "zero_publish_failed":
            self._incident = uuid.uuid4().hex
            self._ack_until = 0.0
            self._reason = reason
            self._latched = True
            self._event("operator_required", request_id, reason=reason)

    def _begin_stop(self) -> None:
        with self._stop_signal_lock:
            self._stop_requests += 1
            self._stop_pending.set()

    def _end_stop(self) -> None:
        with self._stop_signal_lock:
            self._stop_requests -= 1

    def _publish(self, linear: float, angular: float, request_id: str | None) -> bool:
        self._event("publish_attempt", request_id, linear=linear, angular=angular)
        try:
            self._publisher(linear, angular)
        except Exception as exc:
            self._event("publish_error", request_id, linear=linear, angular=angular, error_type=type(exc).__name__)
            return False
        self._event("publish_ok", request_id, linear=linear, angular=angular)
        return True

    def _zero(self, request_id: str | None) -> bool:
        results = []
        for index in range(3):
            results.append(self._publish(0.0, 0.0, request_id))
            if index < 2:
                self._sleep(0.05)
        self._zero_published = all(results)
        self._last_zero_at = self._clock() if self._zero_published else None
        if not self._zero_published:
            self._latch("zero_publish_failed", request_id)
        return self._zero_published

    def stop(self, reason: str = "operator_stop") -> dict:
        """Cancel further nonzero publications and retain a stop until rearm."""
        self._begin_stop()
        request_id = uuid.uuid4().hex
        try:
            with self._lock:
                self._latch(reason, request_id, new_stop=True)
                self._event("stop_requested", request_id, reason=reason)
                ok = self._zero(request_id)
                return {"status": "stopped" if ok else "error", "reason": self._reason,
                        "request_id": request_id, "safety": self.status()}
        finally:
            self._end_stop()

    def set_storm(self, active: bool) -> dict:
        if active:
            self._begin_stop()
        try:
            with self._lock:
                self._storm_active = bool(active)
                self._event("storm_state", active=self._storm_active)
                if active:
                    return self.stop("storm_active")
                # Clearing the trigger does not clear a safety latch.
                return {"status": "storm deactivated", "safety": self.status()}
        finally:
            if active:
                self._end_stop()

    def acknowledge(self, incident: str) -> dict:
        """Authenticated receipt only. No change to the stop or motion gate."""
        with self._lock:
            if not self._latched or incident != self._incident:
                self._event("ack_denied", reason="wrong_incident")
                return {"status": "blocked", "reason": "wrong_incident"}
            self._ack_until = self._clock() + ACK_TTL_SEC
            self._event("acknowledged", expires_at=self._ack_until)
            return {"status": "acknowledged", "safety": self.status()}

    def rearm(self, incident: str) -> dict:
        """Called only after the bridge's separate operator authentication."""
        with self._lock:
            sample = self._sample()
            reason = self._risk(sample, self._clock())
            if not self._latched or incident != self._incident:
                reason = "wrong_incident"
            elif self._clock() >= self._ack_until:
                reason = "ack_required_or_expired"
            elif self._active is not None:
                reason = "motion_request_still_active"
            elif not self._stationary(sample, self._clock()):
                reason = reason or "stationary_state_not_verified"
            if reason:
                self._event("rearm_denied", reason=reason)
                return {"status": "blocked", "reason": reason, "safety": self.status()}
            with self._stop_signal_lock:
                if self._stop_requests:
                    self._event("rearm_denied", reason="stop_pending")
                    return {"status": "blocked", "reason": "stop_pending", "safety": self.status()}
                self._ack_until = 0.0
                self._latched = False
                self._reason = None
                self._stop_pending.clear()
            self._event("rearmed", **self._evidence(sample))
            return {"status": "rearmed", "safety": self.status()}

    def move(self, linear: float, angular: float, duration: float, *, source: str = "unspecified") -> dict:
        """Request a bounded motion; no nonzero publication bypasses this gate."""
        request_id = uuid.uuid4().hex
        try:
            linear, angular, duration = float(linear), float(angular), float(duration)
        except (ValueError, TypeError, OverflowError):
            return {"status": "blocked", "reason": "invalid_command", "request_id": request_id}
        if math.isfinite(linear) and math.isfinite(angular) and linear == angular == 0:
            return self.stop()
        if not all(math.isfinite(v) for v in (linear, angular, duration)) or not 0 < duration <= MAX_DURATION_SEC:
            with self._lock:
                self._event("decision", request_id, allowed=False, reason="invalid_command_or_duration")
            return {"status": "blocked", "reason": "invalid_command_or_duration", "request_id": request_id, "safety": self.status()}
        linear = max(-MAX_LINEAR_MPS, min(MAX_LINEAR_MPS, linear))
        angular = max(-MAX_ANGULAR_RAD_S, min(MAX_ANGULAR_RAD_S, angular))
        if not self._motion_lock.acquire(blocking=False):
            with self._lock:
                self._event("decision", request_id, allowed=False, reason="motion_busy")
            return {"status": "blocked", "reason": "motion_busy", "request_id": request_id, "safety": self.status()}

        result, reason = "completed", None
        try:
            with self._lock:
                self._active = request_id
                self._event("motion_requested", request_id, source=source[:40], linear=linear, angular=angular, duration=duration)
            deadline = self._clock() + duration
            first = True
            while first or self._clock() < deadline:
                first = False
                with self._lock:
                    sample = self._sample()
                    reason = (self._reason or "stop_pending") if (self._latched or self._stop_pending.is_set()) else self._risk(sample, self._clock())
                    if reason:
                        self._latch(reason, request_id)
                        self._event("decision", request_id, allowed=False, reason=reason, **self._evidence(sample))
                        result = "hazard_stop"
                        break
                    # Serialize the software commit with a concurrent stop signal.
                    # An already in-flight subprocess is not a physical interrupt.
                    with self._stop_signal_lock:
                        if self._stop_pending.is_set():
                            reason = "stop_pending"
                            self._latch(reason, request_id)
                            self._event("decision", request_id, allowed=False, reason=reason, **self._evidence(sample))
                            result = "hazard_stop"
                            break
                        # Re-evaluate freshness at the actual publication boundary.
                        sample = self._sample()
                        reason = self._risk(sample, self._clock())
                        if reason:
                            self._latch(reason, request_id)
                            self._event("decision", request_id, allowed=False, reason=reason, **self._evidence(sample))
                            result = "hazard_stop"
                            break
                        self._event("decision", request_id, allowed=True, **self._evidence(sample))
                        self._zero_published = False
                        if not self._publish(linear, angular, request_id):
                            reason = "motion_publish_failed"
                            self._latch(reason, request_id)
                            result = "error"
                            break
                remaining = deadline - self._clock()
                if remaining > 0:
                    self._sleep(min(0.1, remaining))
        except Exception:
            with self._lock:
                reason = "supervisor_error"
                self._latch(reason, request_id)
                result = "error"
        finally:
            with self._lock:
                # Stop can arrive during the last sleep; do not claim completion.
                if self._stop_pending.is_set() and result == "completed":
                    result, reason = "hazard_stop", self._reason or "stop_pending"
                    self._latch(reason, request_id)
                if not self._zero(request_id):
                    result, reason = "error", "zero_publish_failed"
                self._active = None
                self._event("motion_finished", request_id, status=result, reason=reason)
            self._motion_lock.release()
        return {"status": result, "reason": reason, "request_id": request_id,
                "linear": linear, "angular": angular, "duration": duration, "safety": self.status()}
