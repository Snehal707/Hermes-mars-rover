"""Fail-closed client for the bridge's sole supervised motion entry point."""
from __future__ import annotations

import asyncio
import json
import math
import os
import urllib.request


def _request_motion(linear: float, angular: float, duration: float, source: str) -> dict:
    try:
        if not all(math.isfinite(float(value)) for value in (linear, angular, duration)):
            return {"status": "blocked", "reason": "invalid_command"}
        body = json.dumps({"linear": linear, "angular": angular, "duration": duration, "source": source}, allow_nan=False).encode("utf-8")
        url = os.environ.get("BRIDGE_URL", "http://localhost:8765").rstrip("/")
        # A version-specific route prevents accidentally driving an old bridge.
        request = urllib.request.Request(f"{url}/safety/move", data=body, headers={"Content-Type": "application/json"}, method="POST")
        # Do not fall back to an unsupervised local publisher on any error.
        with urllib.request.urlopen(request, timeout=max(15.0, min(30.0, duration) + 15.0)) as response:
            payload = json.loads(response.read())
        if isinstance(payload, dict) and payload.get("status") in {"completed", "stopped", "hazard_stop", "blocked", "error"}:
            # A legacy bridge returning only `completed` is not supervised.
            if isinstance(payload.get("safety"), dict) and payload.get("request_id"):
                return payload
        return {"status": "error", "reason": "unverified_supervisor_response"}
    except Exception:
        return {"status": "error", "reason": "safety_bridge_unavailable_or_response_lost"}


async def request_motion(linear: float, angular: float, duration: float, *, source: str) -> dict:
    return await asyncio.to_thread(_request_motion, linear, angular, duration, source)
