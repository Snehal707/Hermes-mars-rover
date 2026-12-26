"""Chromium layout and fail-closed UI regression checks, using local mock transport only."""
import argparse
from contextlib import ExitStack
from dataclasses import replace
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.safety_supervisor import SafetySample, SafetySupervisor


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def states():
    world = json.loads((ROOT / "reports/v6/worlds/708-1.json").read_text())
    row = world["cases"][4]
    sample = SafetySample(**row["sample"])
    now = [row["decision"]["monotonic_seconds"]]

    def sleep(seconds):
        now[0] += seconds

    gate = SafetySupervisor(lambda *_: None, lambda: sample, environment="mock",
                            clock=lambda: now[0], sleep=sleep)
    result = gate.move(.04, 0, .04)
    incident = result["safety"]["incident_id"]
    sample = replace(sample, odom_at=now[0])
    locked = gate.status()
    gate.acknowledge(incident)
    unsafe = gate.status()
    sample = replace(sample, navcam_repeated=False, navcam_digest=None)
    ack = gate.status()
    require(gate.rearm(incident)["status"] == "rearmed", "mock rearm")
    ready = gate.status()
    return locked, unsafe, ack, ready


def exercise(page, url, folder):
    streams = []
    errors = []
    outgoing = []

    def serve(route):
        r = route.request
        if r.url.startswith(url + "/"):
            return route.continue_()
        if r.method == "POST":
            outgoing.append(r.url.split("?")[0].split("/")[-1])
            if outgoing[-1] == "drive":
                require(r.post_data_json == dict(linear=.04, angular=0, duration=.04), "wrong preset")
        route.fulfill(json={"sessions": [], "hazards": [], "status": "stopped"},
                      headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"})

    page.on("pageerror", lambda err: errors.append(str(err)))
    page.route("**/*", serve)
    page.route_web_socket("**/ws/stream", lambda ws: streams.append(ws))
    # Observe real Web Audio scheduling without assuming a working speaker.
    page.add_init_script("""(() => {
        window.cues = 0;
        const start = OscillatorNode.prototype.start;
        OscillatorNode.prototype.start = function(...args) {
            start.apply(this, args);
            window.cues++;
        };
    })()""")
    page.goto(url)
    page.get_by_text("Telemetry disconnected", exact=True).wait_for()
    for _ in range(100):
        if streams:
            break
        page.wait_for_timeout(50)
    require(streams, "no socket")
    drive = page.get_by_role("button", name="Send", exact=True)
    stop = page.get_by_role("button", name="Emergency stop", exact=True)
    field = page.get_by_label("Safety operator token")
    rearm = page.get_by_role("button", name="Rearm", exact=True)
    require(drive.is_disabled() and stop.is_enabled(), "initial state")

    def send(state):
        streams[-1].send(json.dumps(dict(safety=state, sim_connected=True,
            position=dict(x=.123,y=0,z=0), velocity=dict(linear=.0, angular=0), uptime_seconds=123,
            orientation=dict(roll=0,pitch=0,yaw=0), hazard_detected=not state["ready"])))
        page.wait_for_timeout(130)

    locked, unsafe, ack, armed = states()
    sound = page.get_by_role("button", name="Sound off", exact=True)
    send(armed)
    page.locator("header").get_by_text("Ready", exact=True).wait_for()
    send(dict(armed, current_risk="depth_inside_clearance", ready=False))
    page.locator("header").get_by_text("Inhibited", exact=True).wait_for()
    require(drive.is_disabled() and not field.count(), "stale incident shown as a recovery lock")
    send(armed)
    require(page.evaluate("window.cues") == 0, "sound without opt-in")
    sound.click()
    page.get_by_role("button", name="Sound on", exact=True).wait_for()
    require(page.evaluate("window.cues") == 1, "no test sound")
    send(locked)
    send(locked)
    send(unsafe)
    require(page.evaluate("window.cues") == 2, "repeated or missing incident sound")
    send(dict(locked, incident_id="mock-new-incident"))
    require(page.evaluate("window.cues") == 3, "missed new incident")
    send(dict(locked, current_risk="bridge_unavailable"))
    require(page.evaluate("window.cues") == 4, "stream loss warning")
    page.get_by_role("button", name="Sound on", exact=True).click()
    send(locked)
    require(page.evaluate("window.cues") == 4, "sound while muted")
    page.evaluate("window.AudioContext = undefined")
    sound.click()
    page.get_by_role("button", name="Retry sound").wait_for()
    require(drive.is_disabled() and stop.is_enabled(), "missing audio changed authority")
    sizes = [(1536, 960), (1280, 720), (1024, 768), (768, 900), (390, 844), (320, 720)]
    for w, h in sizes:
        page.set_viewport_size({"width": w, "height": h})
        send(locked)
        page.locator("[data-incident]").wait_for()
        require(drive.is_disabled() and rearm.is_disabled(), "drive or rearm exposed")
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"page overflows at {w}")
        require(page.evaluate("""() => [...document.querySelectorAll('.range, .recovery-controls, .aux, .summary, .brand')]
            .every(e => e.scrollWidth <= e.clientWidth + 1)"""), f"panel overflow at {w}")
        if w >= 1280:
            decision = page.get_by_text("Drive blocked", exact=True).bounding_box()
            require(decision["y"] + decision["height"] <= h, f"Decision below fold at {w}")
        page.evaluate("scrollTo(0, document.body.scrollHeight)")
        retry = page.get_by_role("button", name="Retry sound")
        link = page.get_by_role("link", name="Trial review")
        require(retry.evaluate("""el=>{const r=el.getBoundingClientRect();
            return document.elementFromPoint(r.right-3,r.top+10)===el}"""), f"sound occluded at {w}")
        require(link.bounding_box()["x"] >= 0, "hidden review link")
        require(stop.bounding_box()["y"] < 80, f"stop left viewport at {w}")
        page.evaluate("scrollTo(0, 0)")
        if folder:
            page.screenshot(path=folder / f"mock-{w}.png", full_page=True)
    def inspect(name):
        page.get_by_role("button", name=name, exact=True).click()
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"Overflow in {name}")

    for width in (320, 1280):
        page.set_viewport_size({"width": width, "height": 720})
        send(locked)
        inspect("Route map")
        page.locator("canvas").wait_for()
        inspect("Vehicle")
        page.get_by_text("123 s", exact=True).wait_for()
        inspect("Sessions")
        page.get_by_text("No sessions yet", exact=True).wait_for()
        inspect("Clearance")
        send(dict(locked, lidar_min_m=0.9999, current_risk="obstacle_inside_clearance"))
        page.get_by_text("<1.00 m", exact=True).wait_for()
        page.get_by_text("Min <1.000 m", exact=True).wait_for()
        require(drive.is_disabled() and rearm.is_disabled(), "unsafe range rounded away")
        send(dict(locked, sensor_health=dict(locked["sensor_health"], lidar=False)))
        page.get_by_text("Waiting for all three range channels.", exact=True).wait_for()
        send(locked)
        require(page.locator(".plot circle").count() == 1, "history survived a sensor gap")
        inspect("Decision log")
        page.get_by_text("Drive blocked", exact=True).wait_for()
    field.fill("synthetic")
    send(unsafe)
    require(rearm.is_disabled(), "rearm during fault")
    send(ack)
    require(rearm.is_enabled() and drive.is_disabled(), "ack released drive")
    send(dict(ack, current_risk="bridge_unavailable", sensor_health={}))
    require(not field.count() and drive.is_disabled(), "cached telemetry trusted")
    send(locked)
    require(field.input_value() == "", "credential retained across link loss")
    preset = page.get_by_role("button", name="Request forward", exact=False)
    for value in [None, .9999, 1.5]:
        send(dict(armed, proximity={"minimum": value}))
        require(preset.is_disabled() == (value != 1.5) and not drive.count(), "v7 preset gating")
    proof = {"matched": {"minimum": armed["lidar_min_m"]}, "risk": None}
    extended = dict(armed, proximity={"minimum": 1.5, "age_s": .12}, witness=proof)
    for width, height in sizes:
        page.set_viewport_size({"width": width, "height": height})
        send(extended)
        require(preset.is_enabled(), "valid monitored preset disabled")
        require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "v8 overflow")
        page.get_by_text("Mast subscribers agree", exact=True).wait_for()
        send(dict(extended, proximity={"minimum": 1.5, "age_s": .501}))
        require(preset.is_disabled(), "stale proximity enabled")
        send(dict(extended, witness={"matched": {"minimum": .6}, "risk": "witness_disagreement"}))
        require(preset.is_disabled(), "mismatched witness enabled")
    page.set_viewport_size({"width": 1280, "height": 720})
    send(extended)
    preset.click()
    page.get_by_text("Outcome unconfirmed.", exact=False).wait_for()
    send(dict(locked, proximity={"minimum": 1.5}))
    require(preset.is_disabled(), "locked preset enabled")
    send(armed)
    require(drive.is_enabled() and not rearm.count(), "drive unavailable after rearm")
    if folder:
        page.screenshot(path=folder / "ready.png", full_page=True)
    inspect("Clearance")
    page.wait_for_timeout(3300)
    require(page.locator(".plot").count() == 0, "stale chart")
    if folder:
        page.screenshot(path=folder / "offline.png", full_page=True)
    require(drive.is_disabled() and stop.is_enabled(), "stream watchdog")
    stop.click()
    page.get_by_text("Last stop request confirmed.", exact=False).wait_for(timeout=4000)
    require(outgoing == ["drive", "stop"] and not errors, f"requests {outgoing}, errors {errors}")
    print(json.dumps(dict(environment="mock_browser", widths=[w for w, _ in sizes],
         checks=["prior incident cleared", "opt-in sound", "incident deduplication", "new incident", "link loss sound",
                 "mute", "audio unavailable", "initial lock", "no horizontal overflow", "decision visible at desktop widths",
                 "detail navigation", "sub-metre rounding", "clearance history reset", "sticky stop", "fault veto", "ack stays locked",
                 "bridge fallback", "credential clearing", "rearmed", "stale stream", "emergency POST", "monitored forward preset",
                 "witness mismatch", "stale proximity", "extended display at six widths"],
         passed=True), indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    options = parser.parse_args()
    if options.screenshots:
        options.screenshots.mkdir(exist_ok=True, parents=True)
    with ExitStack() as stack:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        url = f"http://127.0.0.1:{port}"
        server = stack.enter_context(subprocess.Popen(
            ["node", "node_modules/next/dist/bin/next", "start", "-p", str(port), "-H", "127.0.0.1"],
            cwd=ROOT / "dashboard", stdout=subprocess.DEVNULL))
        stack.callback(server.terminate)
        for _ in range(100):
            try:
                with urlopen(url, timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        require(server.poll() is None, "dashboard startup")
        engine = stack.enter_context(sync_playwright())
        browser = engine.chromium.launch()
        stack.callback(browser.close)
        page = browser.new_page()
        page.set_default_timeout(6000)
        exercise(page, url, options.screenshots)


if __name__ == "__main__":
    main()
