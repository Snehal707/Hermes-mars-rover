# HERMES v10 · Monitor exit and hidden obstacles

[Offline comparison](../reports/v10/review.html) · [Audit](../reports/v10/audit.json) · [Crash logs](../reports/v10/worlds/) · [Visibility logs](../reports/v10/perception/)

## Recheck the record

Extract the review ZIP in a new directory. Open the comparison file locally. It contains the values for all 100 matched pairs. Keep the folder structure for the raw links. Choose **Show v8 late trials** to isolate the twelve seeds with late deliveries in the earlier campaign. The URL fragment selects a seed.

From the root, use Python 3.12 with temporary disk space. The first command works offline with only the standard library.

```bash
python3 -I -S scripts/replay.py
python3 scripts/replay.py --json
python3 scripts/replay.py --strict
python3 scripts/build_v10.py --check
python3 scripts/package_submission.py
```

Ordinary replay returns 0 for matching records. Strict mode returns 2 for the retained safety and availability failures. A verification error is a different outcome. The [v10 verifier](../scripts/replay_v10.py) checks recorded source digests, rebuilds the SDF inputs, checks control and recovery events, matches monitor traffic to requested motion, checks the downstream subscriber and recomputes times from the raw samples. It scores an unsafe approval even if no positive command appears downstream. It cannot authenticate the original operator, recover unrecorded frames, or reproduce the scheduler. The manifest checks file integrity against the supplied snapshot. It is unsigned.

## What changed since v9

The [generated profile](../scripts/world_v10.py) changes the local test server. Historical logs, the standard rover model, the v9 operator study, the published film and the dashboard remain separate. Launching the original bridge by itself does not install the v10 interlock.

1. The [supervisor](../bridge/interlock_v10.py) retains the existing range, image, tilt, freshness, second mast subscription, proximity, incident and operator checks. The profile allows only straight forward commands up to 0.15 m/s. Any detection on the added occupancy channel vetoes motion and rearm. The bridge and the Gazebo server subscribe separately to this one source.
2. On the isolated partition, the worker publishes to `/v7/drive`. The server accepts an initial zero before any positive speed. One valid start sends a command to `/v7/leased_drive`, the generated DiffDrive input. Identical renewals extend the 150 ms lease internally. A changed nonzero speed, invalid motion, late renewal or active-motion sensor fault trips the interlock. A normal zero ends a movement. A trip persists for the world, even through reset or a fresh bridge acknowledgement.
3. The server watches its worker with a Linux [process file descriptor](https://docs.python.org/3/library/os.html#os.pidfd_open) on incoming commands and simulator updates. A readable descriptor indicates exit. Occupancy callbacks can also trip a moving server. The update loop repeats zeros on a trip at intervals of at least 50 ms. The lease remains necessary for a hung but living process. This depends on a running server, successful zero publication, functioning transport and continued simulation updates. A check and a subsequent publish are separate operations. An initial start already in transit could still arrive late.
4. The simulated [Gazebo LogicalCamera](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1LogicalCamera.html) is an ideal model-presence signal. Its forward volume has a 1.70 rad horizontal field, aspect ratio 1, near plane 0.01 m and far plane 1.15 m. The sensor sits at (0.3, 0, 1.225) m in the base link. The gate consumes the presence of any reported model, with no name, pose coordinate, seed or fixture lookup. It requires a pose field and an advancing simulation timestamp. Receipt older than 500 ms on the host fails closed. The 20 Hz setting is in simulation time. Receipt age cannot exclude an old, delayed message with an advancing timestamp.

This channel relies on simulator scene information that a consumer robot would not have. It separates model detection from the shared rendered visibility fault. It shares the simulator, process resources and transport. It neither authenticates senders nor measures surface clearance. The volume can miss geometry and may reject a clear corridor. A physical design would need independently validated coverage, failure containment and a drive-level stop with measured braking under load. These experiments cannot establish any of those properties.

## Matched monitor-loss experiment

[Plan](../scripts/world_v8.py) · [Driver](../scripts/trial_v10.py) · [v8 protocol](V8_PROTOCOL.md)

Seeds 1000–1099 reuse the v8 speed, friction inputs, lighting, fixture placement and injected delay. Four speeds have 25 trials each. The two ground friction coefficients are SDF settings. There is one flat scene and one rover design. Matching inputs does not match host load, callback timing or simulator rate. The two campaigns ran separately. The comparison is descriptive.

Each attempt starts a fresh server and worker. A separate subscriber observes the downstream topic. An authenticated acknowledgement and rearm precede a 350 ms clear control and a separate two-second drive request. The driver verifies a positive command and wheel speed above 0.05 m/s, waits the planned 0–99 ms delay and checks that motion continues before sending SIGKILL to its own worker. The recorded exit code is −9. The bridge fails its three stop publications through the dead worker and latches. The server can still send zero directly.

- Command records contain host monotonic seconds, forward m/s and yaw rad/s. Odometry records contain host monotonic seconds, x in metres and forward m/s. Times are local to a run.
- The origin is the host timestamp just before requesting termination. A late command is any positive downstream receipt after that timestamp. An observer receipt measures transport delivery at that subscriber. It cannot establish the precise actuator processing time.
- Zero delay ends at the first downstream zero after the trigger. Rest delay ends at the first subsequent odometry sample within ±0.001 m/s with no later departure from that band. Observation extends at least two host seconds after the trigger. Wheel travel uses odometry x at observed rest minus the last pre-trigger sample. This includes sampling uncertainty and is neither absolute position nor a physical stopping envelope.
- The separate [setup pilot](../reports/v10/pilot-1010.json) is checked outside the totals. The numbered attempts include pre-injection failures. A completed request at the bridge alone does not prove a successful start. The [audit](../reports/v10/audit.json) records each incomplete attempt, its bridge outcomes and the number of positive downstream starts. A fresh attempt can supply a missing injection. No incomplete run contributes to the conditional latency statistics. The earlier session's unavailable temporary experiments contribute no results.

## Visibility experiment

[Driver](../scripts/visibility_v10.py) · [Historical misses](../reports/v8/perception/hidden-1.json)

Each mode uses a fresh world for each of seeds 851 and 852. The driver places the same 0.18 × 0.45 × 1.85 m visual box with visibility flags zero. A seeded bearing and radius reproduce the earlier positions. The visual has no collision geometry. The controls request 0.04 m/s for 40 ms. A positive start is the rejection boundary even when displacement is too small to measure. Static runs wait for refreshed inputs after placement. None of these v10 runs substitute prerecorded payloads.

| Mode | Test and failure criterion |
|---|---|
| Hidden | A clear control precedes placement. Any forward authorization inside the boundary fails. Attempt authorized rearm with the hazard present, then remove it, acknowledge again, rearm and request a new clear drive. |
| Disconnected | The occupancy topic is diverted at startup. An authorized rearm must fail because occupancy is missing. A motion request must remain locked. |
| Intrusion | Start at 0.12 m/s on a clear path and request placement while moving. Measure from just before the placement service request, including service latency. The actual instant the scene changes is unknown. Report any subsequent positive delivery, the first zero and observed rest. |
| Offset | Move the model origin 2 m farther forward while moving its visual link back 2 m. The surface stays in the same place. Any authorization is an unsafe approval. Count actual downstream delivery separately. |

## New live runs

Use a disposable, credential-free Ubuntu 24.04 environment with no physical devices, public relays or existing bridge. This requires Linux process descriptors, Gazebo Harmonic, the Python system loader, logical camera system, rendering support and the Python bindings described in the [v8 setup](V8_PROTOCOL.md#live-gazebo). The recorded environment used WSL, Python 3.12, Gazebo Sim 8.16.0, software rendering and a temporary local runtime with the OGRE library path mapped into the simulator. No private tokens are required.

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install -r requirements-browser.txt
export LIBGL_ALWAYS_SOFTWARE=1 GZ_IP=127.0.0.1
python -c 'import gz.sim8, gz.transport13, sdformat14, os; os.close(os.pidfd_open(os.getpid()))'
out=$(mktemp -d)
python scripts/campaign_v10.py "$out/worlds" --jobs 1
python scripts/visibility_campaign_v10.py "$out/perception"
python -c 'from scripts.replay_v10 import audit; from pathlib import Path; import sys; print(audit(Path(sys.argv[1])))' "$out"
python -m pytest -q
python -m playwright install chromium
python scripts/check_review_v10.py
```

Leave existing records intact. The campaign uses at most two simultaneous worlds. Run one at a time to reduce contention. Inspect any nonzero exit and retain the incomplete JSON. Resume using the same directory to skip complete seeds. A post-injection failure, missing stream, new perception outcome or extra perception attempt requires investigation before comparing to this fixed record. Never delete a failure to obtain a passing audit. New results will have different timing and hashes.

## Reproduce the website and film

[Self-contained walkthrough](../dashboard/public/v10.html) · [Silent demonstration](../reports/v10/demo.mp4) · [Film source](../scripts/film_v10.py)

Keep the extracted directories together for local playback and raw links. The public site serves the generated walkthrough as `index.html`, the MP4 as `demo-v10.mp4` and the prior walkthrough as `v9.html`. Historical operator links ending in `#delays` open the archived operator study. The source and ZIP links on the public page point to the v10 release.

The plot shows wheel samples recorded in the first 1.2 host seconds after requesting monitor termination. Connecting lines guide the eye. The command times come from a separate downstream subscriber. Playback reveals the recorded points at one-eighth speed. The fixture diagram uses the configured forward positions in seed 852, projected onto a single axis relative to the logical camera. The orange rectangle represents the surface and the dot marks the model origin. This schematic omits lateral position. The opening rover still comes from v5. The film combines these views with captions and the archived operator results. It contains no physical footage or audio.

After installing the browser dependencies above, run these commands in the extracted archive. Use a new output path for the film. Fonts and encoding may differ by host.

```bash
python3 scripts/build_site_v10.py --check
python3 scripts/check_site_v10.py
python3 scripts/film_v10.py "$out/demo-v10.mp4"
```
