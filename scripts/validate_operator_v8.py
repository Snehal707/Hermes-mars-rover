"""Live, automated bridge → API → dashboard check, in a disposable local simulation only."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

import httpx
from playwright.sync_api import sync_playwright
from validate_handoff import API, BRIDGE, UI, ROOT, process, require, start, wait
from bridge.guard_v7 import Link
from scripts.world_v7 import build


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check-alerts", action="store_true", help="Exercise the v9 Web Audio control")
    args = parser.parse_args()
    os.chdir(ROOT)
    require(not args.output.exists() and not Path(".env").exists() and
            not Path("hermes_rover/memory/rover_memory.db").exists(), "Use a fresh copy and output")
    os.environ.update(GZ_PARTITION="ui8_"+secrets.token_hex(16), GZ_IP="127.0.0.1", BRIDGE_URL=BRIDGE,
                      NEXT_TELEMETRY_DISABLED="1")
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    from bridge import sensor_bridge as b
    files = ["bridge/guard_v7.py", "bridge/sensor_bridge.py", "bridge/safety_supervisor.py",
             "scripts/validate_operator_v8.py", "bridge/operator_v8.py", "bridge/drive_watchdog.py",
             "bridge/witness_v8.py", "dashboard/components/Flight.tsx", "dashboard/app/globals.css", "scripts/world_v7.py", "api/main.py",
             "dashboard/app/page.tsx", "dashboard/components/GuardedDrive.tsx",
             "dashboard/components/HazardAlert.tsx", "dashboard/components/CommandInput.tsx"]
    if args.check_alerts:
        files.extend(["dashboard/components/OperatorSignal.tsx", "dashboard/components/OperatorSignal.module.css"])
    result = dict(environment="gazebo_browser_automation", passed=False,
                  sha256={name: hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in files})
    try:
        with ExitStack() as stack:
            folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            world = build(folder, 708)
            from bridge.operator_v8 import DisplayGate, prepare
            prepare(folder)
            os.environ["GZ_SIM_RESOURCE_PATH"] = str(folder)
            stack.enter_context(process("gz","sim","-s","-r","--headless-rendering",str(world),
                                        stdout=subprocess.DEVNULL))
            link = Link()
            stack.callback(link.close)
            gate = b._supervisor = DisplayGate(stack, b, link)
            ui = stack.enter_context(process("node", "dashboard/node_modules/next/dist/bin/next", "start",
                                             "dashboard", "-H", "127.0.0.1", stdout=subprocess.DEVNULL))
            client = stack.enter_context(httpx.Client(timeout=10, trust_env=False))
            wait(lambda: ui.poll() is None and client.get(UI).status_code == 200)
            start(stack, b.app, 8765)
            start(stack, "api.main:app", 8000)
            pw = stack.enter_context(sync_playwright())
            browser = pw.chromium.launch()
            stack.callback(browser.close)
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith((UI+"/", API+"/")) else r.abort())
            token = secrets.token_urlsafe()
            os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
            if args.check_alerts:
                page.add_init_script("""(() => {
                    window.cues = 0;
                    const start = OscillatorNode.prototype.start;
                    OscillatorNode.prototype.start = function(...args) {
                        start.apply(this, args);
                        window.cues++;
                    };
                })()""")
            page.goto(UI)
            wait(lambda: gate.status()["current_risk"] is None and gate.status()["stationary_observed"], 45)
            preset = page.get_by_role("button", name="Request forward", exact=False)
            preset.wait_for()
            page.locator("img[alt='Gazebo navigation camera']").wait_for(timeout=10000)
            page.get_by_text("Mast subscribers agree", exact=True).wait_for(timeout=10000)
            result["preview_and_witness"] = True
            if args.check_alerts:
                require(page.evaluate("window.cues") == 0, "unexpected sound")
                page.get_by_role("button", name="Sound off").click()
                page.get_by_role("button", name="Sound on").wait_for()
                require(page.evaluate("window.cues") == 1, "test sound missing")
            page.screenshot(path=args.output.with_suffix(".png"), full_page=True)
            require(preset.is_disabled(), "drive before rearm")
            field = page.get_by_label("Safety operator token")

            def action(label, path, credential):
                field.fill(credential)
                with page.expect_response(lambda r: "/safety/"+path+"?" in r.url) as pending:
                    page.get_by_role("button", name=label, exact=True).click()
                return pending.value

            def capture(name):
                require(not field.count() or field.input_value() == "", "credential not cleared")
                page.evaluate("scrollTo(0,0)")
                page.screenshot(path=args.output.with_name(name+".png"), full_page=True)

            result["invalid_status"] = action("Acknowledge", "ack", "invalid").status
            require(result["invalid_status"] == 403, "wrong credential")
            require(action("Acknowledge", "ack", token).json()["status"] == "acknowledged", "ack refused")
            page.get_by_text("Acknowledged ·", exact=False).wait_for()
            require(preset.is_disabled() and gate.status()["latched"], "ack released movement")
            capture("acknowledged")
            require(action("Rearm", "rearm", token).json()["status"] == "rearmed", "rearm refused")
            page.get_by_text("Motion ready", exact=True).wait_for()
            capture("rearmed")
            if args.check_alerts:
                require(page.evaluate("window.cues") == 1, "duplicate alert")
            with page.expect_response(lambda r: r.url.endswith("/drive") and r.request.method == "POST") as drive:
                preset.click()
            result["drive"] = drive.value.json()["status"]
            require(result["drive"] == "completed", "drive failed")
            with page.expect_response(lambda r: r.url.endswith("/safety/stop") and r.request.method == "POST") as stop:
                page.get_by_role("button", name="Emergency stop").click()
            require(stop.value.json()["status"] == "stopped", "stop unconfirmed")
            page.get_by_text("Motion inhibited", exact=True).wait_for()
            require(preset.is_disabled() and gate.status()["latched"], "stop did not lock")
            if args.check_alerts:
                page.get_by_text("Locked · review", exact=True).wait_for(timeout=5000)
                page.wait_for_timeout(550)
                result["scheduled_cues"] = page.evaluate("window.cues")
                require(result["scheduled_cues"] == 2, "missing or duplicated incident alert")
            capture("stopped")
            result["events"] = gate.events()
            result["monitor"] = link.call("events")["events"]
            require([m["speed"] for m in result["monitor"] if m["speed"]] == [.04], "unexpected drive")
            result["passed"] = True
    finally:
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n")


if __name__ == "__main__":
    main()
