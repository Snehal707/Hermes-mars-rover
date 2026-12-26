# Supervised manual trial

**Status — pending.** The packaged video uses an automated browser. This protocol collects a separate observation from a consenting adult. It cannot establish avoidance or braking on hardware.

## v7 adaptation

The commands below reproduce the historical dashboard study. For v7 start [the isolated bridge](V7_PROTOCOL.md) instead of the separate simulator and bridge commands. Use the same loopback API and dashboard. Request the fixed forward preset in step 4. Close the isolated bridge with Ctrl+C after the stop. Avoid collecting names, screen recordings or credentials.

For each consenting adult, use a random trial number and record only the following fields in a private location. Start a fresh simulation for each trial. Stop if consent is withdrawn. The person can choose to leave the robot locked.

| Scenario | Alert noticed | Cause identified | Acknowledgement retained lock | Rearm correct | Unexpected movement | Notice delay in seconds |
| --- | --- | --- | --- | --- | --- | --- |
| Startup | | | | | | |
| Unattended stop | | | | | | |
| Expired acknowledgement | | | | | | |
| Clear path and fresh drive | | | | | | |

Report the denominator and missing observations per task. Count failures and abandoned trials separately. Report notice delay only when noticed, with the number of unnoticed alerts beside it. Avoid claims about a population from a small convenience sample.

## Set up

Use a disposable extracted copy on one computer, with no rover, ROS relay, hardware adapter, AI gateway, public tunnel or credential file. Install the Python dependencies and build the dashboard as described in the [validation protocol](REPRODUCE.md). Use an isolated Gazebo partition. Start the following in a clean Bash terminal from the project root. Enter a new high-entropy, single-use ASCII credential from a password manager when prompted. It goes to the bridge alone. Do not use a personal password.

```bash
export GZ_PARTITION="manual-$(python -c 'import secrets;print(secrets.token_hex(12))')"
export GZ_IP=127.0.0.1 GZ_SIM_RESOURCE_PATH="$PWD/simulation/models"
export LIBGL_ALWAYS_SOFTWARE=1
unset HERMES_SAFETY_OPERATOR_TOKEN
gz sim -s -r --headless-rendering simulation/worlds/mars_terrain.sdf &
sim=$!
read -rs -p 'Temporary operator credential: ' op
HERMES_SAFETY_OPERATOR_TOKEN="$op" python -m uvicorn bridge.sensor_bridge:app --host 127.0.0.1 --port 8765 &
bridge=$!
unset op
BRIDGE_URL=http://127.0.0.1:8765 python -m uvicorn api.main:app --host 127.0.0.1 --port 8000 &
api=$!
NEXT_TELEMETRY_DISABLED=1 node dashboard/node_modules/next/dist/bin/next start dashboard -H 127.0.0.1 &
ui=$!
```

Check that all processes started, then open the dashboard at `http://127.0.0.1:3000`. Never bypass a refusal. If a port is already in use, isolate the environment before proceeding.

## Observe one incident

1. Explain the two separate buttons. At startup verify the stationary indication and clear surroundings. Enter the credential to acknowledge, then re-enter it to rearm. No command should follow.
2. Have a facilitator issue a software stop at an agreed random point while the operator watches a different part of the dashboard. From another terminal run `curl -fsS -X POST http://127.0.0.1:8000/safety/stop`. No drive is needed to create the incident.
3. Ask the operator to read the incident prefix shown, explain the reason, acknowledge it, then wait at least 16 seconds. Verify that motion remains locked and another acknowledgement is required.
4. Have the operator inspect the sensors and stationary feedback, acknowledge again and rearm. Verify that no previous drive resumes. If the simulation is clear, send a fresh “forward for 1 second” command. Issue another stop.
5. Capture the incident ID, observed reason, whether the alert was noticed, errors, abandoned attempts, lock after acknowledgement, fresh-command result and any unexpected movement. Preserve failures. Record browser display to click using one local timer. Use differences between `operator_required`, `acknowledged`, `rearmed` and the next `motion_requested` in `GET /safety/events` for bridge durations. Never subtract browser clock readings from bridge timestamps. Do not record the credential, password manager, identity or desktop.

After confirming the stop and stationary indication, close the dashboard. From the launch terminal stop only the processes started above.

```bash
kill "$ui" "$api" "$bridge"
wait "$bridge"
kill "$sim"
```

Keep consent and raw observations private. Report anonymized counts and timings only after review. A single participant provides a usability observation, not a population estimate.
