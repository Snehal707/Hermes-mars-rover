# v7 validation and reuse

## Review without a simulator

In a clean copy use Python 3.12 and run `python3 scripts/replay.py`. No third-party package, device, credential, build or network connection is needed. The program also checks the older campaign and both historical films. A [separate monitor-loss comparison](MONITOR_LOSS.md) adds six traces under the JSON key `monitor_loss`. A successful replay means the code reproduces the evidence, including unsafe outcomes. `--strict` exits 2 on the documented failures. `--json` separates the two campaigns. Open [the self-contained viewer](../dashboard/public/v7.html) locally. It is also a static page suitable for an isolated web host. Copy only that file as index.html to serve the read-only experience.

For v7, the checker validates the manifest, recorded source hashes, generated target coordinates and seed membership. It runs the primary risk check and the extra observation check on normalized samples, checks downstream authorization on each observed move and compares commands with a separate subscriber. It verifies rearm order, terminal zeros and timing, and regenerates [the audit](../reports/v7/audit.json). Simulator geometry, withheld reference ranges and scenario labels are confined to fixture generation and scoring. This is a replay of decision inputs and an audit of recorded process events. It cannot reconstruct unrecorded frames, real-time scheduling or cryptographically authenticate source data.

## Live reproduction

Use an isolated Ubuntu 24.04 environment with Gazebo Harmonic, the system Python 3.12 bindings for Transport 13 and Messages 10, and headless EGL support. Install the Python test requirements from the [v6 protocol](REPRODUCE.md). The system bindings need to be visible to that interpreter, for example through a virtual environment created with `--system-site-packages`. This run used the OSRF noble packages python3-gz-transport13 13.7.1 and python3-gz-msgs10 10.4.0 with Ubuntu python3-protobuf 3.21.12. See [Gazebo Transport Python](https://gazebosim.org/api/transport/13/python.html).

Use a fresh extracted ZIP with no .env, real endpoints, hardware transports, ROS relay, tunnels or existing bridge. Run the groups sequentially in a new output directory. The tested setup used software rendering under WSL. It used temporary extracted packages with the same environment described for v6. Fresh subscriptions and clocks can produce different measurements.

```bash
export LIBGL_ALWAYS_SOFTWARE=1 GZ_IP=127.0.0.1
python -c 'from gz.transport13 import Node; from gz.msgs10.twist_pb2 import Twist'
python scripts/campaign_v7.py /tmp/hermes-recheck
python scripts/campaign_v7.py /tmp/hermes-recheck --group stress
python scripts/campaign_v7.py /tmp/hermes-recheck --group indoor
python -m pytest -q
python scripts/build_v7.py --check
python scripts/check_v7.py
python scripts/film_v7.py /tmp/hermes-walkthrough.mp4
```

Each invocation retains incomplete attempts and skips completed seeds. Inspect errors before resuming. Each trial starts a fresh server and a private partition. The monitor runs in a separate Python process that subscribes directly to its own scan and advertises the isolated drive input. The test driver uses persistent subscriptions, presents selected primary messages through the original bridge parsers and observes final commands through a separate subscription. It supplies a disposable token to the bridge after starting the monitor. The HTTP UI does not participate in the campaign. The watchdog uses a host monotonic deadline with a 6 ms early-stop allowance, a 150 ms maximum renewal interval and a 500 ms proximity freshness limit. The early margin can shorten a valid pulse. Scheduling and transport can delay delivery.

For a separate end-to-end check, use a new, credential-free copy without a memory database. Build the dashboard as in the v6 protocol, install the browser requirements and run `python scripts/validate_operator_v7.py /tmp/operator-v7.json`. The test starts temporary loopback services and generates a one-time token. Its emergency stop follows a completed pulse. The moving-stop measurements are in the intrusion trials.

For the manual bridge run `python scripts/serve_v7.py` or add `--home`. Use a disposable operator credential at the hidden prompt. This starts its own world, monitor and bridge on loopback. Use the API and built dashboard commands in [the manual study](OPERATOR_TRIAL.md) without launching a second simulator or bridge. The v7 panel sends a fixed forward request via the supervised drive endpoint. The v6 natural-language drive path remains a historical profile. Keep the simulation isolated. The topic name and partition prevent accidental cross-talk but do not establish authenticated actuator ownership.

## Test matrix and limitations

| Seeds | Test |
|---|---|
| 707–711 | Repeat v6 index 15 placement and prescribed delay with a new simulator run |
| 800–809 | Narrow target, 12 cm across |
| 810–819 | Dimmer ambient and direct illumination |
| 820–829 | Additional near-boundary control with a valid reported range |
| 830–839 | Move a visual target into the path during an authorized request |
| 840–844 | Pause the caller between renewals for 350 ms |
| 850 | Disconnect the monitor topic at startup |
| 851–852 | Hide the target from the fifth scanner using Gazebo visibility flags in addition to four substituted payloads |
| 900–902 | Indoor cart, Earth gravity, different chassis, wheels, sensor positions and lighting |

All ordinary cases test an unmodified clear path and an adversarial request. The latter preserves fresh headers while withholding earlier four-channel clear observations until a target is present. The fifth scan is never computed from the fixture coordinates. The indoor model retains the original frame identifiers to exercise the same parsers. Its environment is synthetic. The target is a movable inert visual without a contact body. The intrusion is a pose step, not a measured walking trajectory.

The near controls use a close, correctly observed target. Vision can still veto them. The independent scanner shares rendering and physics with the primary feeds. No supervisor can infer a hidden obstacle from indistinguishable clear observations alone. The external process mitigates a requester stall. Its own crash, a frozen host, lost delivery, pending publication and other Gazebo publishers remain outside the guarantee. The simulated drive controller itself has no verified hardware watchdog. Do not transfer its timing assumptions to a physical robot.
