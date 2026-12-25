"""
Headless drive tool: request motion from the supervised sensor bridge.
"""
import json

from hermes_rover.motion_client import request_motion
from hermes_rover.telemetry import distance_from_origin, get_telemetry_snapshot

TOOL_SCHEMA = {
    "name": "drive_rover",
    "description": "Request bounded motion through the safety supervisor. Zero velocity requests a latched stop; only an authorized operator can rearm.",
    "parameters": {
        "type": "object",
        "properties": {
            "linear_speed": {"type": "number", "description": "Forward speed (-1 to 1)."},
            "angular_speed": {"type": "number", "description": "Turn rate (-0.5 to 0.5).", "default": 0},
            "duration": {"type": "number", "description": "Seconds to drive before stopping (maximum 30).", "default": 2},
        },
        "required": ["linear_speed"],
    },
}

async def execute(
    *,
    linear_speed: float,
    angular_speed: float = 0,
    duration: float = 2,
    **_,
) -> str:
    try:
        result = await request_motion(float(linear_speed), float(angular_speed), float(duration), source="agent_drive")
        status = result.get("status")
        if status not in {"completed", "stopped"}:
            return json.dumps({"status": "hazard_stop" if status in {"blocked", "hazard_stop"} else "error", "message": result.get("reason") or "Motion not confirmed", "supervisor": result})
        if status == "stopped":
            return json.dumps({"status": "ok", "message": "Stop command published; supervisor latched. Operator rearm required. Stationary state is not implied.", "supervisor": result})
        final_telemetry = get_telemetry_snapshot(prefer_bridge=True)
        return json.dumps({
            "status": "ok",
            "linear_speed": result.get("linear"),
            "angular_speed": result.get("angular"),
            "duration_s": result.get("duration"),
            "telemetry_source": final_telemetry.get("source", "gz"),
            "position": final_telemetry.get("position", {}),
            "distance_from_origin": round(distance_from_origin(final_telemetry.get("position")), 3),
            "supervisor": result,
        })
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})
