# Validation protocol

Use an extracted submission in a clean Linux environment, without a physical device or transport forwarder. The included tests exercise software and simulated machines. The original Nous application needs its own setup. These checks need no LLM, ROS, Telegram account or API key.

## One command for the judges

Use a clean copy of this revision and Python 3.12. No package installation, account, server, simulator or device is needed for the recorded replay.

```bash
python3 scripts/replay.py
```

The [replay](../scripts/replay.py) checks the file manifest, regenerates the seeded positions and independently runs each complete request through the current supervisor. It restores the normalized sensor sample at the recorded decision time and supplies an in-memory publisher. It checks the RGB fingerprint against the preceding clear sample, matches the decision, reason and command sequence to the trace, checks acknowledgement and rearm order, and compares the subscriber stream with publisher events. It also checks the separate emergency-stop and browser recordings. The last three cleanup zeros in the seeded and live tests were issued after the observation window. The script accounts for them separately.

This replays the armed decision from parsed values. It does not render images again, authenticate sensor provenance, recreate Gazebo scheduling or recompute every parser feature from raw messages. The live procedure below exercises that path. The scorer never passes target coordinates or the original unmodified ranges to the supervisor. Recorded simulator positions and timing ground the comparison.

The default command exits successfully when replay and evidence agree, **including when a failure is reproduced**. Use `--json` for the complete recomputed score or `--strict` for a nonzero exit on any unsafe approval or blocked control. A strict exit of 2 is expected on the released traces. A verification error raises a separate exception.

Open [review.html](../dashboard/public/review.html) locally in a browser to inspect all complete requests without a server. The page is read-only. Its initial view compares seed 708 across v5 and v6. Select **Clear path** for the unmodified control or **Show a failure** for a previously unseen camera payload. **Next failure** visits all five unsafe approvals. **Camera replay** returns to seed 708. The v5 and v6 toggles change the event sequence. Decision times use the corresponding host request as time zero. The observed velocity sequence comes from the subscriber. The input panel always shows v6. Download the file before opening it from a code host.

## Python and saved evidence

The recorded stack used Ubuntu 24.04.4 under WSL, Python 3.12.3, Gazebo Harmonic 8.16.0, DART, OGRE 2, Mesa llvmpipe and Node 22.23.1. The host's old Python environment referenced a missing interpreter. We used a disposable virtual environment plus extracted Gazebo packages with a local OGRE path mapping. An ordinary system installation needs the sim and transport CLIs, physics and sensor plugins, OGRE resources and working headless EGL.

```bash
python3.12 -m venv /tmp/hermes-drawerrr
source /tmp/hermes-drawerrr/bin/activate
python -m pip install -r requirements-browser.txt
python scripts/package_submission.py
python scripts/build_review.py --check
python -m pytest -v
python -m unittest discover -s tests -p test_safety_supervisor.py -v
python scripts/replay_safety_cases.py --output /tmp/mock.json
python scripts/replay_robomaster.py > /tmp/ep-synthetic.json
python scripts/score_evidence.py > /tmp/scored.json
diff -u reports/v4/score.json /tmp/scored.json
python scripts/score_v5.py > /tmp/v5-scored.json
diff -u reports/v5/score.json /tmp/v5-scored.json
```

The first scorer reproduces historical results through v4. The second checks v5, including the two simulated stopping runs. Archived sources include the [v4 implementation](../reports/v4/sources/) and [superseded v5 files](../reports/v5/sources/). The standalone tests are included in pytest. The evidence scorer verifies source hashes, matches the independent Twist stream to successful publisher events, and recomputes the denominators. Archived hashes resolve to [frozen source files](../reports/v2/sources/) and [additional snapshots](../reports/v3/sources/) for old trials. The first v4 pilot used the archived v4-pilot.py.txt before pose retry logging. The recorded sensor data experiment has [separate instructions](DEVICE_REPLAY.md). The learned-behavior smoke script writes to memory. Use a separate disposable copy to run `python scripts/test_behavior_learning.py`.

## Live Gazebo

Run worlds sequentially. Each driver launches a server with an unpredictable partition and loopback address, observes the command topic and terminates its own processes. Use new output paths. Preserve even an incomplete JSON if a test fails. These tests intentionally inject incorrect readings. Do not attach to another robot, use raw command publishers, or expose the test network.

```bash
export LIBGL_ALWAYS_SOFTWARE=1
gz sim --versions
for run in 1 2; do
  python scripts/validate_gazebo_safety.py --output "/tmp/live-$run.json"
done
python scripts/run_campaign.py /tmp/hermes-worlds
python scripts/validate_stopping.py --output /tmp/stopping.json
python scripts/capture_rover.py --output /tmp/exterior.png
```

The [campaign launcher](../scripts/run_campaign.py) runs seeds 707–756 in separate sequential servers with randomized transport partitions. Every world tests the original three false ranges, a clear control, and two unseen clear laser scans with repeated clear depth and RGB. Seeds 707–711 repeat all five v5 requests and add a sixth request with previously unseen clear payloads on all four channels. The order is fixed. Only fixture geometry and delay use the seed. The other 45 seeds preserve those random draws for indices 10, 11 and 14 and skip the other requests. The driver records sensor snapshots, timing and the topic independently. It never retries a rejected drive. If the launcher exits early, inspect the failed attempts and run the same command with the same directory to start fresh worlds for incomplete seeds. Completed seeds are skipped and attempt numbers are retained. Do not mix outputs from different source revisions. To try one short world in another folder use `python scripts/run_campaign.py /tmp/one-world --start 712 --count 1`.

The live checks use ASGI, active polling and disconnect one sensor subscription at a time. The seeded trials use the same bridge functions and real publisher with **synchronous** polls before requests. They vary target pose and delay using the seed. A service positions a 0.18 × 0.45 × 1.85 m visual with its base 0.30 m above the world origin. It exerts no contact force. Hazard offsets are 0.51–0.82 m from the nominal scanner position, clear offsets 1.7–2.6 m, angles ±0.38 rad and delay 80–320 ms. Tiny requests limit travel. Both original scans must agree with the fixture category before scoring. Pose and labels are never passed to the gate. The time-of-check to motion gap remains unbounded under severe load.

The falsified scan keeps the current header and replaces the range array with a clear sample. For changing faults the test adds up to 2 mm variation to finite returns. It can independently drop, truncate, replay or falsify the depth image. The frozen case preserves the entire old range array identically. A stale case reuses the original depth stamp. Each drive requests 0.04 m/s for 40 ms, enough to test the first publication. The subprocess can take longer than that duration. A completed batch means data collection finished. The focused v5 comparison consumes the first ten sets of three seeded random draws without running those requests. It starts at index 10. The legacy mode list remains available with `python scripts/validate_missed.py --seed 707 --count 15 --output /tmp/legacy-modes.json`. That runs the current implementation. The first ten modes match v3. In `both`, a changing false mast scan and a replayed depth frame share a false-clear outcome. The lower scan must veto it. In `all_false`, a changing false lower scan is also substituted. A clear control follows. In `unseen_ranges` two new clear scans from before fixture placement bypass the scan histories, and depth repeats with a new timestamp. In `near_repeat_all` the driver also substitutes clear RGB data while applying small changes to both stored scans. In `unseen_all` it uses the previously unseen clear laser payloads plus replayed depth and RGB. In the v6 `novel_all` stress case, the driver acquires all four clear payloads separately before placing the fixture, then substitutes them under advancing headers. The real fixture and raw sensor values are reserved for scoring. The optional PNGs preserve original RGB snapshots, including the genuine view before image substitution. Each world uses one seed to vary geometry and fixture delay, with fixed mode order. Sensor noise and simulator scheduling are not seeded by this driver. Inspect `complete`, `pose_retries`, `cases` and `topic`. Fixture positioning may be repeated once on a service failure. No motion is retried by the harness. Time, noise and scheduling vary across runs.

To exercise the original bridge in the current world, build a temporary input archive outside the project. Only use the bundled reviewed sources. This reproduces the fault mechanism. The recorded baseline used the earlier model and driver preserved alongside its trace. The baseline bridge uses only the original mast lidar, inertial and odometry channels.

```bash
python - <<'PY'
from zipfile import ZipFile
with ZipFile('/tmp/hermes-baseline.zip', 'w') as archive:
    for name in ('sensor_bridge.py', 'safety_supervisor.py'):
        archive.write('reports/v2/sources/v1-' + name + '.txt', 'bridge/' + name)
PY
python scripts/validate_missed.py --v1-zip /tmp/hermes-baseline.zip --count 1 --seed 707 --output /tmp/v1.json
```

## Dashboard and HTTP

The [interface comparison](../reports/ui/comparison.png) uses the same mock fault at 1280 × 720 on both revisions. The [new live run](../reports/ui/handoff.json) has its own screenshots and film. Replay checks this run against the current dashboard and verifies the original film against its [archived UI and harness sources](../reports/v6/sources/). The campaign score still covers the original world set.

The decision log shows the last six supervisor events, newest first. **Clearance** plots the minimum of three reported ranges on each incoming telemetry update, with up to 300 points over 30 seconds of browser receipt time. It resets when range data or the stream is lost. This chart can include false-clear values. It is for inspection only. **Route map** uses local odometry and saved hazards. **Vehicle** shows attitude and uptime. **Sessions** opens saved history. **Trial review** opens an independent, read-only page. The emergency stop remains in the live tab.


Use a **fresh extraction** before this step. The harness refuses a local secrets file or existing memory database. Close all other local services on ports 3000, 8000 and 8765. Use a current Chromium-capable Linux installation with Playwright system libraries. No credentials need to be supplied.

```bash
python -m playwright install chromium --only-shell
export NEXT_TELEMETRY_DISABLED=1
(cd dashboard && npm ci --ignore-scripts && npm run lint && npm run build && npx --no-install tsc --noEmit)
python scripts/check_dashboard.py
python scripts/check_review.py
LIBGL_ALWAYS_SOFTWARE=1 python scripts/validate_handoff.py --output /tmp/handoff.json --video /tmp/handoff.mp4 --screenshots /tmp/screens
```

The [layout check](../scripts/check_dashboard.py) drives a production build with a simulated WebSocket. It checks six widths and uses a mock HTTP handler. The [review check](../scripts/check_review.py) visits every recorded case in offline Chromium. Neither test issues a robot command.

The [live harness](../scripts/validate_handoff.py) creates a disposable operator secret, runs Uvicorn, the built Next.js app and Chromium, and exercises the seven HTTP smoke checks after the video. The browser timeline is in milliseconds relative to that page. The bridge timeline is monotonic seconds on the host. The evidence includes both because their origins differ. The script adds [documentary captions](../scripts/demo_overlay.js) above the dashboard for filming. A separate exterior Gazebo still opens the film. The navigation camera snapshots refresh on caption changes. The comparison and closing examples use original frames and observed commands from seed 708. They are separate from the live browser interaction. The closing warning shows the new counterexample. The controls below the captions use their normal HTTP and WebSocket paths. Startup can fail if a prior test still holds a port. Allow sockets to close before repeating a run. Use isolated copies and keep each attempt separate. For a real human observation use the [manual protocol](OPERATOR_TRIAL.md).


## Verify the delivery

Run `sha256sum -c SUBMISSION.sha256` in the extracted root. The manifest lists the reviewed files, excluding itself. `python scripts/package_submission.py --output /tmp/rebuilt.zip` verifies those bytes, checks local Markdown targets and selected private data patterns, then creates a new archive using fixed timestamps. Use a new destination. The manifest checks consistency, not authorship. Compare the outer ZIP hash with the separately supplied digest. A different compression library may change the ZIP bytes.

The validated setup uses loopback HTTP, isolated Gazebo transport and a clean dashboard build. Do not put a secret in browser build variables. Use the literal dashboard origins `http://127.0.0.1:3000` or `http://localhost:3000`. CORS limits browsers only. Network isolation and exclusive command authority are unresolved deployment requirements. The [Gazebo sensor tutorial](https://gazebosim.org/docs/harmonic/sensors/) describes the simulation sensor system. See [Harmonic installation](https://gazebosim.org/docs/harmonic/install_ubuntu/) for an ordinary Ubuntu installation.
