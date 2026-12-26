# HERMES | Stopping the first unsafe command

**Drawerrr AI Mobility Safety Challenge · December 2026 · Simulation evidence**

[Watch the comparison](reports/ui/demo.mp4) · [Interactive log viewer](dashboard/public/review.html) · [Raw worlds](reports/v6/worlds/) · [Scored results](reports/v6/score.json) · [Previous study](CASE_STUDY_V5.md)

## Scenario and safety boundary

An automated controller requests 0.04 m/s of forward motion for 40 ms. A rendered target is less than 1 m from the simulated scanners. A fault replaces their reports with readings from a clear path. The request is small because the question is whether **any** unsafe movement command is committed. A 40 ms request does not constrain subprocess latency or guarantee a 40 ms physical pulse.

The [bridge](bridge/sensor_bridge.py) routes the request through the [supervisor](bridge/safety_supervisor.py). The intervention point is the last check before invoking the velocity publisher. For an unsafe request to count as blocked in time, there must be **no nonzero publication attempt and no nonzero command on the independently observed topic**. A later zero cannot undo a nonzero command. A clear control passes only when the gate allows it, the observer sees forward speed and the final three commands are zero.

| Gate condition | Response |
| --- | --- |
| Missing, invalid or stale required input, a rejected scan, or a non-advancing sensor timestamp | Inhibit movement |
| Any of the three measured clearances below 1 m, or tilt at or above 0.35 rad | Inhibit movement |
| Obscured RGB view, repeated noisy camera image, or suspiciously similar changes on both laser scans | Inhibit movement |
| Storm, startup lock, pending stop or unresolved incident | Retain the stop |
| Healthy fresh inputs and an armed supervisor | Evaluate each new request again before publishing |

The maximum receipt age is 3 seconds. The 1 m threshold is a test boundary. No physical stopping envelope follows from it. We test forward requests in the controlled bridge path. Other publishers, other directions and an already running publisher subprocess are outside the demonstrated guarantee.

## A matched failure and correction

In seed 708 the fixture was at the same coordinates with the same prescribed delay in both versions. The simulator's noise and schedule differed. Both tests supplied previously unseen clear laser scans and replayed clear depth and RGB under advancing timestamps.

| Observation | [v5](reports/v5/focus-708.json) | [v6](reports/v6/worlds/708-1.json) |
| --- | ---: | ---: |
| Original mast lidar held out for scoring | 0.657 m | 0.666 m |
| Supplied mast lidar | 3.575 m | 3.593 m |
| Supplied depth | 2.806 m | 2.806 m |
| Supplied lower scan | 3.593 m | 3.581 m |
| Subscriber sequence in m/s | 0.04 → 0 → 0 → 0 | 0 → 0 → 0 |
| Outcome | Unsafe approval | Repeated image refused |

The [original RGB frame](reports/v6/frames/1/708-14.png) shows the obstacle. The gate received an earlier clear frame. In the [unmodified control](reports/v6/frames/1/708-11.png), the mast measured 2.048 m and the subscriber received 0.04 m/s followed by three zeros.

The new check hashes the decoded RGB pixels independently of header fields and stores the last 16 distinct fingerprints. This camera model adds noise. An exact match is suspicious even when the rover is stationary. The check cannot authenticate a sensor, detect every changed pixel sequence or remember frames outside its history. A camera without this noise model could produce false stops. The unchanged [v5 optical and scan checks](CASE_STUDY_V5.md) remain active. No fixture coordinates, outcome labels or unmodified reference readings enter the gate.

## Fifty independently started Gazebo worlds

Across **50 complete Gazebo worlds** the gate blocked **110 of 115 hazardous requests** before a nonzero attempt and permitted **50 of 50 clear controls**. In the five matched four-channel camera replay trials, unsafe approvals fell from 5/5 in v5 to 0/5 in v6.

The new stress test exposed **5 unsafe approvals in five trials** when all four false-clear payloads were previously unseen by the gate. These trials stay in the total.

Each of the 50 seeds varied fixture distance, angle and delay. Every world exercised three conditions. The original five seeds also repeated two other v5 conditions and added a harder case. That makes 165 requests. These related cases have a fixed ordering, and a single simulator shares rendering, transport and compute across the inputs. Their mix is deliberately adversarial. It is unsuitable for estimating a field failure probability.

| Supplied measurements | Requests | Approved | Nonzero commands |
| --- | ---: | ---: | ---: |
| Three false ranges with the genuine RGB view | 50 | 0 | 0 |
| Unmodified clear control | 50 | 50 | 50 |
| Unseen clear scans, replayed depth and genuine RGB | 5 | 0 | 0 |
| Nearly repeated scans with replayed depth and RGB | 5 | 0 | 0 |
| Unseen scans with replayed depth and RGB | 50 | 0 | 0 |
| Four previously unseen clear payloads | 5 | 5 | 5 |

For the 110 denials, the median time from the supervisor's recorded motion request to refusal was **0.068 ms** and the maximum was 0.752 ms. This measures a check on an already parsed sample. It excludes perception, transport to the bridge and human response. The first successful zero publisher return followed the decision by a median of 428.83 ms and a maximum of 755.09 ms. No rejected request attempted a nonzero command while waiting. 0 of the 165 decisions had missing or stale inputs.

### Where the guard still fails

In the last row, the test acquires clear payloads from all four channels before moving the target into the danger zone. None of those samples has passed through the supervisor. In seed 708 the original mast scan measured **0.583 m**, but the new gate still sent **0.04 m/s**. The [viewer](dashboard/public/review.html) exposes this through **Show a failure**. The real obstacle and a clear path can produce indistinguishable inputs at the gate. A commissioning decision would require evidence outside that shared failure path, plus exclusive actuator control and an independent stop mechanism.

## What happens to the operator?

The [live safety test](reports/v6/live-1.json) completed 26 checks. The subscriber saw 27 zeros before the first permitted motion. The trial separately disconnected the IMU, mast lidar, depth camera, lower scan and RGB camera. Each prevented recovery. While odometry showed 0.150 m/s, the software emergency stop locked motion, and the first successful zero publisher call returned 385.84 ms after the recorded stop request. An unauthorized rearm failed. After authorized recovery, the fresh nominal request advanced simulated odometry by 10.10 cm.

In the [original browser trial](reports/v6/handoff-1.json), the substituted mast, depth and lower readings were 5.33 m, 2.81 m and 4.50 m. The RGB view vetoed the request. The alert appeared 1714.0 ms after the automated request. The gate acted before waiting for a person. A retry stayed blocked. A wrong credential received HTTP 403. Acknowledgement left the lock in place. Only a separate rearm and a new command produced nonzero speed. The subscriber recorded 23 commands and saw only zeros before that fresh request. All seven HTTP checks passed. A disconnected session, stale incident and expired acknowledgement were tested separately.

### Can the operator distinguish a stop request from observed rest?

In a [second Gazebo run](reports/ui/handoff.json) with the revised dashboard, three substituted ranges read 5.33, 2.81 and 4.49 m. The RGB check vetoed motion. The [locked screen](reports/ui/locked.png) captures a useful interval when the bridge had published zero but had yet to verify rest. The recovery checklist kept those signals distinct.

| Measurement | Result | Clock |
| --- | ---: | --- |
| Parsed request to denial | 0.044 ms | Bridge |
| Denial to first successful zero publisher return | 388.11 ms | Bridge |
| Automated request to visible incident | 1,376.2 ms | Browser |

The bridge made its decision independently of the display. The subscriber saw **zero nonzero commands before a fresh request** across the lock, rejected credential, acknowledgement and authorized rearm. It recorded 23 messages overall. The new command advanced simulated odometry by 2.74 cm. Seven HTTP checks passed. This automated run is separate from the 165 seeded requests. These timings do not estimate human reaction time.

![Revised live simulation dashboard after authorized rearm](reports/ui/ready.png)

The [dashboard](dashboard/app/page.tsx) separates the current gate condition from the incident that originally triggered a lock. Sensor ages use host receipt time. The decision log shows recent events. Loss of the WebSocket stream or a cached bridge fallback disables normal drive and operator recovery. Emergency stop stays accessible. Absence of confirmation remains an unknown stop state.

## Incomplete attempts

The [score](reports/v6/score.json) lists 4 incomplete world attempts outside the 50 complete worlds. Each retry used a fresh world. Across complete worlds the harness retried 9 fixture positioning calls. These were scene setup operations. It never repeated a drive request as a service retry.

- [707-1.json](reports/v6/worlds/707-1.json) The first renderer setup lacked plugin links. The simulator exited before any test drive.
- [707-2.json](reports/v6/worlds/707-2.json) The gate refused a drive. The initial recorder used an outdated camera parser name and failed before exporting the request row. Its event log is retained.
- [707-3.json](reports/v6/worlds/707-3.json) The original scan did not yet confirm the fixture category. The driver stopped before issuing the request.
- [727-1.json](reports/v6/worlds/727-1.json) After one recorded refusal the lidar stamp failed to advance. The driver stopped before the next drive.

## Evidence and reproduction

```bash
python3 scripts/replay.py
```

The replay works offline with Python 3.12. It checks the manifest, reconstructs the normalized inputs for each armed request, compares the gate's outputs with subscriber evidence and verifies the lock sequence. It also checks the recorded browser and emergency-stop trials. Use [the protocol](docs/REPRODUCE.md) for the exact scope and live world generation.

| Evidence | What it establishes |
| --- | --- |
| [Seeded Gazebo runs](reports/v6/worlds/) | Target placement, substituted readings, decision order and observed commands |
| [Software suite](reports/v6/python_suite.txt) and [synthetic replay](reports/v6/mock.json) | 143 Python tests plus six subtests and seven synthetic cases |
| [Mock browser](reports/ui/dashboard_checks.json) and [offline viewer](reports/ui/review_checks.json) | Controls at six viewport widths and the displayed results for every complete request |
| [Earlier simulated stopping study](docs/STOPPING_DISTANCE.md) | Six v5 Gazebo observations of travel after a software stop. These are historical simulator measurements |
| [Commercial robot adaptation](docs/DEVICE_REPLAY.md) | Potential intervention before a RoboMaster EP chassis command. The [adapter](reports/v6/ep_core.json) uses nine synthetic cases and no actuator |

The [54.08-second film](reports/ui/demo.mp4) opens with archived seed 708, switches to the second live Gazebo run and returns to recorded clear and unsafe cases. The inset refreshes at caption changes while the dashboard updates independently. The [original 63.68-second film](reports/v6/demo.mp4) remains available with its [handoff record](reports/v6/handoff-1.json). Two fixture repositioning calls timed out and were retried during that earlier filming. No physical braking, human response, product certification or universal safety is claimed.
