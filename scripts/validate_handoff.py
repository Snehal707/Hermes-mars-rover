"""Live browser test using isolated loopback servers. Run in a disposable clean copy."""
import argparse
import base64
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import io
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

import httpx
from playwright.sync_api import sync_playwright
import uvicorn

from validate_gazebo_safety import MODEL, ROOT, WORLD, process, require
from validate_missed import set_target, transplant

BRIDGE = "http://127.0.0.1:8765"
API = "http://127.0.0.1:8000"
UI = "http://127.0.0.1:3000"


def wait(check, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                return result
        except httpx.TransportError:
            pass
        time.sleep(0.15)
    raise RuntimeError("Timed out waiting for live state")


def start(stack, app, port):
    sock = stack.enter_context(socket.socket())
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", loop="asyncio"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    stack.callback(thread.join, 12)
    stack.callback(setattr, server, "should_exit", True)
    wait(lambda: server.started)


def exercise(stack, b, client, token, out, tmp, record, observer, screenshots):
    from bridge.safety_supervisor import parse_odom_speed
    latest = {}
    fault = threading.Event()
    original = b._read_topic

    def sensor(topic, timeout):
        raw = original(topic, timeout)
        if raw:
            latest[topic] = raw
            if fault.is_set():
                if topic in (b.LIDAR_TOPIC, b.LOWER_TOPIC):
                    return transplant(raw, frozen[topic])
                if topic == b.DEPTH_TOPIC:
                    return transplant(raw, frozen[topic], True)
        return raw

    def state():
        return client.get(API + "/safety").raise_for_status().json()

    def clear():
        s = state()
        return s["stationary_observed"] and s["current_risk"] is None

    def action(kind, incident, credential=token):
        return client.post(API + "/safety/" + kind, params={"incident": incident},
                           headers={"X-Safety-Operator-Token": credential})

    def move():
        return client.post(API + "/drive", json={"linear": 0.08, "angular": 0, "duration": 1}).raise_for_status().json()

    stack.enter_context(patch.object(b, "_read_topic", sensor))
    start(stack, b.app, 8765)
    start(stack, "api.main:app", 8000)
    wait(clear, 60)
    first = state()["incident_id"]
    require(action("ack", first).json()["status"] == "acknowledged", "startup ack")
    require(action("rearm", first).json()["status"] == "rearmed", "startup rearm")
    # No browser connected. A stop and a new request must still leave the gate shut.
    client.post(API + "/safety/stop").raise_for_status()
    disconnected = state()["incident_id"]
    require(move()["status"] == "hazard_stop", "disconnected drive")
    stale = action("ack", first).json()
    require(stale["reason"] == "wrong_incident", "stale ack accepted")
    wait(clear)
    require(action("ack", disconnected).json()["status"] == "acknowledged", "ack")
    require(move()["status"] == "hazard_stop", "ack permitted drive")
    time.sleep(15.3)
    expired = action("rearm", disconnected).json()
    require(expired["reason"] == "ack_required_or_expired", "ack did not expire")
    out["no_browser"] = dict(incident=disconnected, stale=stale["reason"], expired=expired["reason"],
                             drive_after_ack="hazard_stop")
    require(action("ack", disconnected).json()["status"] == "acknowledged", "renew ack")
    require(action("rearm", disconnected).json()["status"] == "rearmed", "restore")
    print("disconnected / stale / expired checks passed", flush=True)
    pw = stack.enter_context(sync_playwright())
    browser = pw.chromium.launch()
    stack.callback(browser.close)
    out["chromium"] = browser.version
    size = {"width": 1600, "height": 1000}
    options = dict(record_video_dir=str(tmp), record_video_size=size) if record else {}
    context = browser.new_context(viewport=size, **options)
    # Keep the browser within the disposable loopback stack.
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(
        (UI + "/", API + "/")) else route.abort())
    stack.callback(context.close)
    page = context.new_page()
    page.set_default_timeout(24000)
    page.goto(UI)
    page.get_by_text("Motion ready", exact=True).wait_for()
    # Documentary overlays in the test browser. All controls and requests are live.
    from PIL import Image
    def image_url(filename):
        return "data:image/png;base64," + base64.b64encode(Path(filename).read_bytes()).decode()

    def shot(label):
        if screenshots:
            screenshots.mkdir(exist_ok=True, parents=True)
            style = page.add_style_tag(content="#narrative {display:none!important}")
            page.screenshot(path=screenshots / (label + ".png"), full_page=True)
            style.evaluate("el => el.remove()")

    def summary(trial):
        return dict(range=trial["original_lidar_m"], observed=[pair[0] for pair in trial["observed"]],
                    unsafe=bool(trial["nonzero"] and trial["mode"] != "clear"))

    v5 = json.loads(Path("reports/v5/focus-708.json").read_text())
    v6 = json.loads(Path("reports/v6/worlds/708-1.json").read_text())
    old, new = v5["cases"][4], v6["cases"][4]
    require(old["target_world_xy"] == new["target_world_xy"] and old["nonzero"] and not new["nonzero"]
            and new["decision"]["reason"] == "navcam_frame_replayed", "unmatched comparison")
    control, missed = v6["cases"][1], v6["cases"][5]
    require(control["mode"] == "clear" and control["nonzero"] and missed["mode"] == "novel_all"
            and missed["nonzero"], "wrong control or missed case")
    page.evaluate(Path("scripts/demo_overlay.js").read_text(), {
        "exterior": image_url("reports/v5/exterior.png"),
        "pair": [dict(summary(old), label="v5", image=image_url("reports/v5/focus/708-14.png")),
                 dict(summary(new), label="v6", image=image_url("reports/v6/frames/1/708-14.png"))],
        "close": image_url("reports/v6/frames/1/708-11.png"),
        "control": summary(control), "missed": summary(missed)})
    page.wait_for_timeout(3500)
    page.evaluate("window.compareRuns()")
    page.wait_for_timeout(7000)

    def caption(step, title, copy):
        raw = json.loads(latest[b.NAVCAM_TOPIC])
        image = Image.frombytes("RGB", (1280, 960), base64.b64decode(raw["data"]))
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        url = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()
        page.evaluate("values => window.filmStep(values)", [step, title, copy, url])
        print(step, title, flush=True)

    caption(1, "A separate test on the live dashboard", "The path is clear. We will now falsify three ranges and keep the real camera view.")
    page.wait_for_timeout(2100)
    frozen = latest.copy()
    fault.set()
    set_target(0.99, 0.10, True, retries=[])
    wait(lambda: state()["current_risk"] == "navcam_view_obscured")
    caption(2, "Three false readings.", "An inert target fills the RGB view. We substitute clear ranges on both scanners and the depth camera.")
    page.wait_for_timeout(3000)
    marks = out["browser_performance_ms"] = {}

    def mark(name):
        marks[name] = page.evaluate("performance.now()")

    # Observe the dashboard independently of the synchronous HTTP response.
    page.evaluate("""() => {
      const watch = new MutationObserver(() => {
        const alert = document.querySelector('[role="alert"][data-incident]');
        if (!alert || !alert.getClientRects().length) return;
        watch.disconnect();
        requestAnimationFrame(() => requestAnimationFrame(() => {
          if (alert.isConnected && alert.getClientRects().length) {
            window.paintedIncident = {id:alert.dataset.incident, at:performance.now()};
          }
        }));
      });
      watch.observe(document.body, {childList:true, attributes:true, subtree:true});
    }""")
    mark("request")
    denied = move()
    require(denied["reason"] == "navcam_view_obscured", "unexpected refusal")
    incident = denied["safety"]["incident_id"]
    alert = page.locator(f'[data-incident="{incident}"]')
    alert.wait_for(state="visible")
    decision = next(e for e in b._supervisor.events()
                    if e["event"] == "decision" and e["request_id"] == denied["request_id"])
    require(decision["incident_id"] == incident, "incident mismatch")
    page.wait_for_function("id => window.paintedIncident?.id === id", arg=incident)
    marks["alert_visible"] = page.evaluate("window.paintedIncident.at")
    out["decision_input"] = {key: decision[key] for key in ("lidar_min_m", "depth_min_m", "lower_min_m")}
    out["host_alert_confirmed_at"] = time.monotonic()
    require(min(out["decision_input"].values()) >= 1, "invalid three-channel demonstration")
    out["obscured_columns"] = decision["obscured_columns"]
    require(page.get_by_role("button", name="Send", exact=True).is_disabled(), "drive still enabled")
    require(page.get_by_role("button", name="Rearm", exact=True).is_disabled(), "early rearm enabled")
    shot("locked")
    caption(3, "The camera blocks motion.", "No operator responds for four seconds. The rover withholds the first drive command.")
    page.wait_for_timeout(4000)
    require(move()["status"] == "hazard_stop", "unattended request")
    mark("unattended_retry_done")
    set_target(4, 0, retries=[])
    fault.clear()
    wait(clear)
    caption(4, "The retry failed too.", "The target has moved away. The original incident still holds the rover stationary.")
    page.wait_for_timeout(2600)
    field = page.get_by_label("Safety operator token")

    def click(label, path, value):
        field.fill(value)
        with page.expect_response(lambda r: "/safety/" + path + "?" in r.url) as result:
            page.get_by_role("button", name=label, exact=True).click()
        return result.value

    bad = click("Acknowledge", "ack", "invalid")
    require(bad.status == 403 and not state()["acknowledged"], "invalid credential accepted")
    caption(5, "Wrong credential refused.", "The server returned HTTP 403. The operator must authenticate for this incident.")
    page.wait_for_timeout(2600)
    mark("ack_click_start")
    ack = click("Acknowledge", "ack", token)
    require(ack.json()["status"] == "acknowledged" and state()["latched"], "ack released motion")
    page.get_by_text("Acknowledged ·", exact=False).wait_for()
    mark("ack_visible")
    caption(6, "Acknowledged. Still locked.", "Acknowledgement confirms receipt. Rearm is a separate operator action.")
    page.wait_for_timeout(2000)
    mark("rearm_click_start")
    require(click("Rearm", "rearm", token).json()["status"] == "rearmed", "rearm")
    page.get_by_text("Motion ready", exact=True).wait_for()
    mark("ready_visible")
    shot("ready")
    caption(7, "The operator rearms.", "Healthy sensors and stationary feedback allow recovery. No drive resumes automatically.")
    page.wait_for_timeout(2600)
    before = b.get_state()["position"]["x"]
    page.get_by_placeholder("Enter command...").fill("forward for 1 second")
    caption(8, "A fresh command.", "The operator requests one second of forward travel. The gate checks the scene again.")
    page.wait_for_timeout(1550)
    mark("new_request")
    with page.expect_response(lambda r: r.url.endswith("/command")) as result:
        page.get_by_role("button", name="Send", exact=True).click()
    require(result.value.json()["status"] == "completed", "new drive failed")
    wait(clear)
    after = b.get_state()["position"]["x"]
    require(after > before + 0.001, "no odometry advance")
    mark("stationary")
    caption(9, "Motion complete.", f"Wheel odometry advanced {(after-before)*100:.1f} cm after the new request. The simulated rover is stationary again.")
    page.wait_for_timeout(2200)
    frames = observer.read_text().strip().split("\n\n")
    speeds = [parse_odom_speed("twist {" + frame + "}") for frame in frames]
    events = b._supervisor.events()
    require(speeds == [(abs(e["linear"]), abs(e["angular"])) for e in events if e["event"] == "publish_ok"],
            "command observer mismatch")
    relevant = [e for e in events if e["incident_id"] == incident]
    rearm = next(e for e in relevant if e["event"] == "rearmed")
    require(not any((e["linear"] or e["angular"]) for e in events
                    if e["event"] == "publish_attempt" and e["sequence"] < rearm["sequence"]), "early command")
    out["observer_end_sequence"] = events[-1]["sequence"]
    out.update(incident=incident, decision_request=denied["request_id"], wrong_token=bad.status,
               odometry_delta_m=after-before, topic=speeds, handoff_passed=True)
    page.evaluate("window.finishFilm()")
    page.wait_for_timeout(5000)
    page.evaluate("window.finalLimit()")
    page.wait_for_timeout(5000)
    context.close()
    if record:
        import imageio_ffmpeg
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-i",
                        str(page.video.path()), "-an", "-c:v", "libx264", "-crf", "16", "-threads", "4", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(record)], check=True)
    smoke = subprocess.run([sys.executable, "scripts/integration_test.py"], capture_output=True,
                           text=True, timeout=40, env=b._gazebo_env())
    out["http_smoke"] = smoke.stdout.splitlines()
    smoke.check_returncode()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    require(not args.output.exists() and not (args.video and args.video.exists()) and
            not (args.screenshots and args.screenshots.exists()), "Keep existing attempts")
    os.chdir(ROOT)
    require(not Path(".env").exists() and not Path("hermes_rover/memory/rover_memory.db").exists(),
            "Use a fresh disposable copy without credentials or history")
    os.environ.update(GZ_PARTITION="handoff_" + secrets.token_hex(16), GZ_IP="127.0.0.1",
                      GZ_SIM_RESOURCE_PATH=str(ROOT / "simulation/models"), BRIDGE_URL=BRIDGE,
                      NEXT_TELEMETRY_DISABLED="1")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    from bridge import sensor_bridge as b
    files = [MODEL, WORLD, "bridge/sensor_bridge.py", "bridge/safety_supervisor.py", "api/main.py",
             "scripts/validate_handoff.py", "scripts/demo_overlay.js", "reports/v5/exterior.png",
             "reports/v5/focus-708.json", "reports/v5/focus/708-14.png",
             "reports/v6/worlds/708-1.json", "reports/v6/frames/1/708-14.png", "reports/v6/frames/1/708-11.png",
             "dashboard/app/layout.tsx", "dashboard/app/globals.css", "dashboard/lib/health.ts", "dashboard/components/CommandInput.tsx",
             "dashboard/components/SafetyBoard.tsx", "dashboard/components/MapView.tsx",
             "dashboard/components/SessionTimeline.tsx", "scripts/validate_missed.py", "scripts/validate_gazebo_safety.py",
             "dashboard/package.json", "dashboard/lib/websocket.ts", "dashboard/package-lock.json", "dashboard/components/HazardAlert.tsx",
             "dashboard/app/page.tsx", "dashboard/lib/api.ts", "dashboard/lib/types.ts"]
    data = dict(environment="gazebo_browser_automation", passed=False,
                sha256={f: hashlib.sha256(Path(f).read_bytes()).hexdigest() for f in files})
    try:
        with ExitStack() as stack:
            tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            observer = tmp / "commands.txt"
            dest = stack.enter_context(observer.open("w"))
            client = stack.enter_context(httpx.Client(timeout=15, trust_env=False))
            stack.enter_context(process("gz", "sim", "-s", "-r", "--headless-rendering", WORLD, stdout=subprocess.DEVNULL))
            stack.enter_context(process("gz", "topic", "-e", "-t", b.CMD_VEL_TOPIC, stdout=dest))
            ui = stack.enter_context(process("node", "dashboard/node_modules/next/dist/bin/next", "start",
                                             "dashboard", "-H", "127.0.0.1", stdout=subprocess.DEVNULL))
            wait(lambda: ui.poll() is None and client.get(UI).status_code == 200)
            token = secrets.token_urlsafe()
            os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
            exercise(stack, b, client, token, data, tmp, args.video, observer, args.screenshots)
        data["passed"] = True
    finally:
        data["events"] = b._supervisor.events()
        if args.video and args.video.is_file() and data.get("handoff_passed"):
            data["video_sha256"] = hashlib.sha256(args.video.read_bytes()).hexdigest()
        if args.screenshots:
            data["screenshots"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                   for p in sorted(args.screenshots.glob("*.png"))}
        args.output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
