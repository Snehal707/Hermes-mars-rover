"""pytest: FastAPI endpoints. Run with: PYTHONPATH=. pytest tests/test_api.py -v"""
import os
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient
import api.main as api_main

# Ensure repo root on PYTHONPATH
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in os.environ.get("PYTHONPATH", ""):
    sys.path.insert(0, str(ROOT))

from api.main import app, _PDF_AVAILABLE, _report_text_to_pdf_bytes


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api_main.memory_manager, "DB_PATH", str(tmp_path / "test.db"))
    # Unit tests must never contact a running rover, even if BRIDGE_URL is set.
    async def offline():
        return None

    async def forbidden(*args):
        pytest.fail("Unexpected motion request")

    monkeypatch.setattr(api_main, "_bridge_status", offline)
    monkeypatch.setattr(api_main, "_bridge_drive", forbidden)
    with TestClient(app) as test_client:
        yield test_client


def test_status_endpoint(client):
    resp = client.get("/status")
    assert resp.status_code == 502


def test_command_endpoint(client, monkeypatch):
    async def drive(linear, angular, duration):
        assert (linear, angular, duration) == (0.35, 0, 2)
        return {"status": "completed"}

    monkeypatch.setattr(api_main, "_bridge_drive", drive)
    resp = client.post("/command", json={"text": "forward 5"})
    assert resp.status_code == 200
    data = resp.json()
    assert "response" in data
    assert data["status"] == "completed"


def test_command_endpoint_routes_complex_mission_to_hermes(client, monkeypatch):
    async def fake_bridge_status():
        return {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "orientation": {"roll": 0.0, "pitch": 0.0, "yaw": 0.0},
            "velocity": {"linear": 0.0, "angular": 0.0},
            "hazard_detected": False,
            "uptime_seconds": 1.0,
            "sim_connected": True,
        }

    async def fake_hermes(text: str, user_id: str | None = None, mission_context: dict | None = None):
        assert "explore" in text.lower()
        assert user_id == "42"
        assert mission_context is not None
        assert mission_context["session_id"]
        assert mission_context["telemetry"]["hazard_detected"] is False
        assert "intent:explore" in mission_context["context_signature"]
        return {
            "response": "Hermes completed the autonomous exploration sweep.",
            "status": "completed",
            "completed": True,
            "partial": False,
        }

    monkeypatch.setattr(api_main, "_bridge_status", fake_bridge_status)
    monkeypatch.setattr(api_main, "_run_hermes_command", fake_hermes)

    resp = client.post("/command", json={"text": "Explore the area autonomously.", "user_id": "42"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "completed"
    assert "Hermes completed" in data["response"]


def test_sessions_endpoint(client):
    resp = client.get("/sessions")
    assert resp.status_code == 200
    data = resp.json()
    assert "sessions" in data
    assert isinstance(data["sessions"], list)


def test_sessions_endpoint_includes_active_live_session(client, monkeypatch):
    monkeypatch.setattr(api_main.memory_manager, "get_sessions", lambda limit=50: [])
    monkeypatch.setattr(
        api_main.memory_manager,
        "get_active_live_session",
        lambda: {
            "session_id": "live-session-1",
            "start_time": "2026-03-12T12:00:00",
            "distance_traveled": 1.75,
            "hazards_detected": 2,
        },
    )

    resp = client.get("/sessions")
    assert resp.status_code == 200
    data = resp.json()
    assert data["sessions"][0]["session_id"] == "live-session-1"
    assert data["sessions"][0]["distance_traveled"] == pytest.approx(1.75)
    assert data["sessions"][0]["hazards_encountered"] == 2


def test_sessions_endpoint_dedupes_duplicate_session_ids(client, monkeypatch):
    monkeypatch.setattr(
        api_main.memory_manager,
        "get_sessions",
        lambda limit=50: [
            {
                "session_id": "dup-session",
                "start_time": "2026-03-13T12:00:00",
                "end_time": "2026-03-13T12:10:00",
                "distance_traveled": 2.0,
                "photos_taken": 0,
                "hazards_encountered": 0,
                "skills_used": "drive",
                "summary": "latest",
            },
            {
                "session_id": "dup-session",
                "start_time": "2026-03-13T11:00:00",
                "end_time": "2026-03-13T11:10:00",
                "distance_traveled": 1.0,
                "photos_taken": 0,
                "hazards_encountered": 1,
                "skills_used": "navigate",
                "summary": "older",
            },
        ],
    )
    monkeypatch.setattr(api_main.memory_manager, "get_active_live_session", lambda: None)
    monkeypatch.setattr(api_main, "_active_live_session_record", lambda: None)

    resp = client.get("/sessions")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["sessions"]) == 1
    assert data["sessions"][0]["summary"] == "latest"


def test_hazards_endpoint(client):
    resp = client.get("/hazards")
    assert resp.status_code == 200
    data = resp.json()
    assert "hazards" in data
    assert isinstance(data["hazards"], list)


def test_storm_endpoints(client, monkeypatch):
    async def fake_safety_request(method, path, *, payload=None, token=None):
        assert (method, path) == ("POST", "/safety/storm")
        if payload["active"]:
            return 200, {"status": "stopped", "safety": {"latched": True}}
        assert token == "test-only-credential"
        return 200, {"status": "storm deactivated", "safety": {"latched": True}}
    monkeypatch.setattr(api_main, "_bridge_safety_request", fake_safety_request)
    resp_activate = client.post("/storm/activate")
    assert resp_activate.status_code == 200
    assert resp_activate.json().get("status") == "storm activated"

    resp_deactivate = client.post("/storm/deactivate", headers={"X-Safety-Operator-Token": "test-only-credential"})
    assert resp_deactivate.status_code == 200
    assert resp_deactivate.json().get("status") == "storm deactivated"


def test_command_reports_safety_denial(client, monkeypatch):
    async def blocked(*args):
        return {"status": "hazard_stop", "reason": "obstacle_inside_clearance", "safety": {"latched": True}}
    async def no_telemetry():
        return None
    monkeypatch.setattr(api_main, "_bridge_drive", blocked)
    monkeypatch.setattr(api_main, "_bridge_status", no_telemetry)
    data = client.post("/command", json={"text": "forward 5"}).json()
    assert data["status"] == "hazard_stop"
    assert "not completed" in data["response"]


def test_stop_bypasses_mission_runner_even_with_mission_words(client, monkeypatch):
    async def forbidden(*args, **kwargs):
        pytest.fail("Emergency stop must not wait for the mission runner")
    async def stop_drive(linear, angular, duration):
        assert (linear, angular) == (0, 0)
        return {"status": "stopped", "safety": {"latched": True}}
    async def no_telemetry():
        return None
    monkeypatch.setattr(api_main, "_run_hermes_command", forbidden)
    monkeypatch.setattr(api_main, "_bridge_drive", stop_drive)
    monkeypatch.setattr(api_main, "_bridge_status", no_telemetry)
    assert client.post("/command", json={"text": "stop autonomous mission"}).json()["status"] == "stopped"


@pytest.mark.skipif(not _PDF_AVAILABLE, reason="fpdf2 not installed")
def test_pdf_report_converter_handles_unicode():
    pdf_bytes = _report_text_to_pdf_bytes("HERMES Mars Rover - Session Report\nEmoji: 😀\nDash: —")
    assert isinstance(pdf_bytes, (bytes, bytearray))
    assert bytes(pdf_bytes).startswith(b"%PDF")

@pytest.mark.skipif(not _PDF_AVAILABLE, reason="fpdf2 not installed")
def test_report_pdf_save_returns_persistent_absolute_path(client, monkeypatch, tmp_path):
    doc_cache = (tmp_path / ".hermes" / "document_cache").resolve()
    monkeypatch.setattr(api_main, "DOCUMENT_CACHE_DIR", doc_cache)

    resp = client.get("/report/pdf/save")
    assert resp.status_code == 200
    data = resp.json()
    assert data.get("success") is True

    saved_path = Path(data["path"])
    assert saved_path.is_absolute()
    assert saved_path.exists()
    assert saved_path.parent == doc_cache
    assert saved_path.suffix.lower() == ".pdf"
    assert saved_path.read_bytes().startswith(b"%PDF")


def test_no_ready_state_from_cached_telemetry():
    previous = {"sim_connected": True, "safety": {
        "incident_id": "test-incident", "ready": True, "acknowledged": True,
        "sensor_health": {"depth": True}, "stationary_observed": True}}
    cached = api_main._fallback_telemetry_payload(previous)
    assert previous["safety"]["ready"]
    assert not cached["safety"]["ready"]
    assert not cached["safety"]["stationary_observed"]
    assert not cached["safety"]["acknowledged"]
    assert not cached["safety"]["sensor_health"]
    assert cached["safety"]["current_risk"] == "bridge_unavailable"


def test_dashboard_origins(client):
    for origin, permitted in [("http://127.0.0.1:3000", True), ("https://example.invalid", False)]:
        response = client.options("/safety/ack", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-Safety-Operator-Token"})
        assert (response.headers.get("access-control-allow-origin") == origin) == permitted
