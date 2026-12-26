"""
Headless sensor bridge: polls gz topics (odometry, IMU) every 500ms, exposes HTTP API.
No rclpy; subprocess gz topic only. Port 8765.
"""
from concurrent.futures import ThreadPoolExecutor
import hmac
import math
import os
import re
import subprocess
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel
from bridge.safety_supervisor import (
    SafetySample, SafetySupervisor, parse_imu_tilt, parse_lidar_clearance,
    parse_odom_speed, accept_sensor_receipt, parse_depth, parse_lower_scan, decode_navcam, source_stamp, ScanHistory, CameraHistory,
)

ODOM_TOPIC = "/rover/odometry"
IMU_TOPIC = "/rover/imu"
NAVCAM_TOPIC = "/rover/navcam_left"
LOWER_TOPIC = "/rover/lower_scan"
DEPTH_TOPIC = "/rover/guard_depth"
LIDAR_TOPIC = "/rover/lidar"
# Current Perseverance SDF: 360 horizontal by 16 vertical samples.
LIDAR_EXPECTED_RANGES = 360 * 16
CMD_VEL_TOPIC = "/rover/cmd_vel"
WORLD_NAME = os.environ.get("HERMES_GZ_WORLD_NAME", "mars_surface")
STATS_TOPIC = f"/world/{WORLD_NAME}/stats"
POLL_INTERVAL = float(os.environ.get("HERMES_BRIDGE_POLL_INTERVAL_SEC", "0.5"))
HAZARD_TILT_RAD = 0.35
TOPIC_TIMEOUT_SEC = float(os.environ.get("HERMES_BRIDGE_TOPIC_TIMEOUT_SEC", "2.0"))
SIM_CONNECTED_GRACE_SEC = float(os.environ.get("HERMES_BRIDGE_SIM_GRACE_SEC", "6.0"))
_TOPIC_POOL = ThreadPoolExecutor(max_workers=7)

_state_lock = threading.Lock()
_state = {
    "position": {"x": 0.0, "y": 0.0, "z": 0.0},
    "orientation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
    "velocity": {"linear": 0.0, "angular": 0.0},
    "hazard_detected": False,
    "uptime_seconds": 0.0,
    "sim_connected": False,
    "_start_time": None,
    "_last_ok_time": 0.0,
}
_safety_sample = SafetySample()
_camera_history = CameraHistory()
_scan_history = ScanHistory()
_lower_history = ScanHistory()
_last_source_stamps: dict[str, tuple[int, int]] = {}


def _gazebo_env() -> dict[str, str]:
    # Operator authority belongs to the bridge, never the CLI subprocess.
    env = os.environ.copy()
    env.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    return env


def _read_topic(topic: str, timeout_sec: float = TOPIC_TIMEOUT_SEC) -> str:
    try:
        result = subprocess.run(
            ["gz", "topic", "-e", "-t", topic, "-n", "1"]
            + (["--json-output"] if topic in (DEPTH_TOPIC, NAVCAM_TOPIC) else []),
            env=_gazebo_env(),
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        return (result.stdout or "").strip() if result.returncode == 0 else ""
    except (subprocess.TimeoutExpired, FileNotFoundError, Exception):
        return ""


def _parse_odom(raw: str) -> tuple[dict, dict]:
    """Return (position {x,y,z}, velocity {linear, angular})."""
    pos = {"x": 0.0, "y": 0.0, "z": 0.0}
    vel = {"linear": 0.0, "angular": 0.0}
    if not raw:
        return pos, vel
    # position { x: ... y: ... z: ... }
    m = re.search(
        r"position\s*\{\s*x:\s*([\d.e+-]+)\s*y:\s*([\d.e+-]+)\s*z:\s*([\d.e+-]+)",
        raw,
        re.I | re.S,
    )
    if m:
        pos["x"], pos["y"], pos["z"] = float(m.group(1)), float(m.group(2)), float(m.group(3))
    else:
        m2 = re.search(r"position\s*\{\s*x:\s*([\d.e+-]+)\s*y:\s*([\d.e+-]+)", raw, re.I | re.S)
        if m2:
            pos["x"], pos["y"] = float(m2.group(1)), float(m2.group(2))
    # linear { x: ... } -> use x as linear speed magnitude
    lm = re.search(r"linear\s*\{\s*x:\s*([\d.e+-]+)", raw, re.I | re.S)
    if lm:
        vel["linear"] = float(lm.group(1))
    am = re.search(r"angular\s*\{\s*z:\s*([\d.e+-]+)", raw, re.I | re.S)
    if am:
        vel["angular"] = float(am.group(1))
    return pos, vel


def _quat_to_rpy(x: float, y: float, z: float, w: float) -> tuple[float, float, float]:
    """Quaternion (x,y,z,w) to roll, pitch, yaw in radians."""
    roll = math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))
    sinp = 2 * (w * y - z * x)
    pitch = math.asin(max(-1, min(1, sinp)))
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    return roll, pitch, yaw


def _parse_imu(raw: str) -> tuple[dict, bool]:
    """Return (orientation {roll, pitch, yaw}, hazard_detected)."""
    orient = {"roll": 0.0, "pitch": 0.0, "yaw": 0.0}
    hazard = False
    if not raw:
        return orient, hazard
    # Find the "orientation {" block first
    block_match = re.search(r'orientation\s*\{([^}]*)\}', raw, re.I | re.S)
    if block_match:
        block = block_match.group(1)
        # Extract x, y, z, w only from within that block; default x,y,z to 0.0, w to 1.0
        mx = re.search(r'\bx:\s*([\d.e+-]+)', block)
        my = re.search(r'\by:\s*([\d.e+-]+)', block)
        mz = re.search(r'\bz:\s*([\d.e+-]+)', block)
        mw = re.search(r'\bw:\s*([\d.e+-]+)', block)
        x = float(mx.group(1)) if mx else 0.0
        y = float(my.group(1)) if my else 0.0
        z = float(mz.group(1)) if mz else 0.0
        w = float(mw.group(1)) if mw else 1.0
        orient["roll"], orient["pitch"], orient["yaw"] = _quat_to_rpy(x, y, z, w)
        tilt = math.acos(max(-1, min(1, 1 - 2 * (x * x + y * y))))
        hazard = tilt > HAZARD_TILT_RAD
    return orient, hazard


def _publish_twist(linear_x: float, angular_z: float) -> None:
    payload = f"linear: {{x: {linear_x}, y: 0, z: 0}}, angular: {{x: 0, y: 0, z: {angular_z}}}"
    subprocess.run(
        ["gz", "topic", "-t", CMD_VEL_TOPIC, "-m", "gz.msgs.Twist", "-p", payload],
        env=_gazebo_env(),
        capture_output=True,
        timeout=2,
        check=True,
    )


def _get_safety_sample() -> SafetySample:
    with _state_lock:
        return _safety_sample


_supervisor = SafetySupervisor(_publish_twist, _get_safety_sample, start_latched=True)


def _sample_received_at(name: str, raw: str, valid: bool, now: float) -> float | None:
    """A repeated or retrograde supplied source stamp is not a fresh reading."""
    return accept_sensor_receipt(name, raw, valid, now, _last_source_stamps)


def _poll_once() -> None:
    global _safety_sample
    def timed_read(topic: str) -> tuple[str, float]:
        return _read_topic(topic, TOPIC_TIMEOUT_SEC), time.monotonic()

    odom_future = _TOPIC_POOL.submit(timed_read, ODOM_TOPIC)
    imu_future = _TOPIC_POOL.submit(timed_read, IMU_TOPIC)
    lidar_future = _TOPIC_POOL.submit(timed_read, LIDAR_TOPIC)
    depth_future = _TOPIC_POOL.submit(timed_read, DEPTH_TOPIC)
    lower_future = _TOPIC_POOL.submit(timed_read, LOWER_TOPIC)
    navcam_future = _TOPIC_POOL.submit(timed_read, NAVCAM_TOPIC)
    stats_future = _TOPIC_POOL.submit(timed_read, STATS_TOPIC)

    odom_raw, odom_received = odom_future.result()
    imu_raw, imu_received = imu_future.result()
    lidar_raw, lidar_received = lidar_future.result()
    depth_raw, depth_received = depth_future.result()
    depth = parse_depth(depth_raw)
    lower_raw, lower_received = lower_future.result()
    lower_min = parse_lower_scan(lower_raw)
    rgb_raw, rgb_received = navcam_future.result()
    rgb = decode_navcam(rgb_raw)
    stats_raw, _ = stats_future.result()
    try:
        pos, vel = _parse_odom(odom_raw) if odom_raw else (None, None)
    except (ValueError, OverflowError):
        pos, vel = None, None
    try:
        orient, hazard = _parse_imu(imu_raw)
    except (ValueError, OverflowError):
        orient, hazard = None, True
    imu_tilt = parse_imu_tilt(imu_raw)
    lidar_min = parse_lidar_clearance(lidar_raw, expected_count=LIDAR_EXPECTED_RANGES)
    odom_speed = parse_odom_speed(odom_raw)
    any_ok = bool(odom_raw or imu_raw or lidar_raw or stats_raw)
    cycle_now = time.monotonic()

    with _state_lock:
        navcam_at = None
        if rgb and rgb[1] > _last_source_stamps.get("navcam", (0, 0)):
            _last_source_stamps["navcam"] = rgb[1]
            navcam_at = rgb_received
        depth_at = None
        if depth and depth[1] > _last_source_stamps.get("depth", (0, 0)):
            _last_source_stamps["depth"] = depth[1]
            depth_at = depth_received
        rejected = lidar_min is not None and not _scan_history.accept(lidar_raw, LIDAR_EXPECTED_RANGES)
        lower_valid = lower_min is not None and _lower_history.accept(lower_raw, 605)
        _safety_sample = SafetySample(
            obscured_columns=rgb[0] if rgb else None, navcam_at=navcam_at,
            navcam_stamp=rgb[1] if rgb else None,
            navcam_digest=rgb[2] if rgb else None,
            navcam_repeated=_camera_history.repeated(rgb[2]) if navcam_at is not None else False,
            low_scan_innovation=_scan_history.low_innovation and _lower_history.low_innovation,
            lower_min_m=lower_min, lower_stamp=source_stamp(lower_raw),
            lower_at=_sample_received_at("lower", lower_raw, lower_valid, lower_received),
            scan_rejected=rejected,
            depth_min_m=depth[0] if depth else None, depth_at=depth_at,
            depth_stamp=depth[1] if depth else None, lidar_stamp=source_stamp(lidar_raw),
            imu_tilt_rad=imu_tilt,
            imu_at=_sample_received_at("imu", imu_raw, imu_tilt is not None, imu_received),
            lidar_min_m=lidar_min,
            lidar_at=_sample_received_at("lidar", lidar_raw, lidar_min is not None and not rejected, lidar_received),
            odom_linear_mps=odom_speed[0] if odom_speed is not None else None,
            odom_angular_rad_s=odom_speed[1] if odom_speed is not None else None,
            odom_at=_sample_received_at("odometry", odom_raw, odom_speed is not None, odom_received),
        )
        if pos is not None and vel is not None:
            _state["position"] = pos
            _state["velocity"] = vel
        if imu_raw and orient is not None:
            _state["orientation"] = orient
            _state["hazard_detected"] = hazard
        if _state["_start_time"] is not None:
            _state["uptime_seconds"] = round(cycle_now - _state["_start_time"], 2)
        if any_ok:
            _state["_last_ok_time"] = cycle_now
        _state["sim_connected"] = (cycle_now - _state["_last_ok_time"]) < SIM_CONNECTED_GRACE_SEC


def _poller_loop(shutdown: threading.Event) -> None:
    while not shutdown.is_set():
        _poll_once()
        shutdown.wait(POLL_INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with _state_lock:
        _state["_start_time"] = time.monotonic()
        _state["_last_ok_time"] = 0.0
    shutdown = threading.Event()
    t = threading.Thread(target=_poller_loop, args=(shutdown,), daemon=True)
    t.start()
    # Every process restart requires a new authorized rearm. No persisted or
    # previous ready state can silently resume movement.
    _supervisor.stop("startup_requires_operator")
    try:
        yield
    finally:
        # Best effort on orderly shutdown; cannot replace a hardware watchdog.
        shutdown.set()
        _supervisor.stop("bridge_shutdown")
        t.join(timeout=TOPIC_TIMEOUT_SEC + 1)


app = FastAPI(title="Rover Sensor Bridge", lifespan=lifespan)


@app.get("/")
def get_state():
    """Latest position, orientation, velocity, hazard_detected, uptime_seconds."""
    with _state_lock:
        result = {
            "position": dict(_state["position"]),
            "orientation": dict(_state["orientation"]),
            "velocity": dict(_state["velocity"]),
            "hazard_detected": _state["hazard_detected"],
            "uptime_seconds": _state["uptime_seconds"],
            "sim_connected": _state["sim_connected"],
        }
    # Do not acquire the supervisor lock while holding the telemetry lock.
    safety = _supervisor.status()
    result["safety"] = safety
    result["hazard_detected"] = bool(result["hazard_detected"] or safety["latched"] or safety["current_risk"] is not None)
    return result


@app.get("/state")
def get_state_alias():
    """Backward-compatible alias for clients probing /state."""
    return get_state()


@app.get("/sensors")
def get_sensors_alias():
    """Backward-compatible alias for clients probing /sensors."""
    return get_state()


@app.get("/health")
def health():
    with _state_lock:
        sim_connected = _state["sim_connected"]
    return {"status": "ok", "sim_connected": sim_connected}


class DriveBody(BaseModel):
    linear: float
    angular: float
    duration: float
    source: str = "direct_bridge"


@app.post("/drive")
@app.post("/safety/move")
def drive(body: DriveBody):
    """All project motion commits must go through this supervisor."""
    return _supervisor.move(body.linear, body.angular, body.duration, source=body.source)


@app.get("/safety")
def safety_status():
    return _supervisor.status()


@app.get("/safety/events")
def safety_events():
    """Bounded, process-local audit events suitable for exporting a replay trace."""
    return {"events": _supervisor.events()}


@app.post("/safety/stop")
def safety_stop():
    return _supervisor.stop()


def _require_safety_operator(token: str | None) -> None:
    expected = os.environ.get("HERMES_SAFETY_OPERATOR_TOKEN", "")
    if not expected or token is None or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Operator credential required")


@app.post("/safety/ack")
def safety_ack(incident: str = "", x_safety_operator_token: str | None = Header(default=None, alias="X-Safety-Operator-Token")):
    _require_safety_operator(x_safety_operator_token)
    return _supervisor.acknowledge(incident)


@app.post("/safety/rearm")
def safety_rearm(incident: str = "", x_safety_operator_token: str | None = Header(default=None, alias="X-Safety-Operator-Token")):
    _require_safety_operator(x_safety_operator_token)
    return _supervisor.rearm(incident)


class StormBody(BaseModel):
    active: bool


@app.post("/safety/storm")
def safety_storm(body: StormBody, x_safety_operator_token: str | None = Header(default=None, alias="X-Safety-Operator-Token")):
    if not body.active:
        _require_safety_operator(x_safety_operator_token)
    return _supervisor.set_storm(body.active)
