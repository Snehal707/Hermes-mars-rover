# HERMES v7 | When four sensors agree and the path is blocked

**Drawerrr AI Mobility Safety Challenge · Simulation evidence · December 2026**

[Comparison film](reports/v7/demo.mp4) · [Interactive evidence](dashboard/public/v7.html) · [Audit and timings](reports/v7/audit.json) · [Reproduce](docs/V7_PROTOCOL.md) · [Previous study](CASE_STUDY_V6.md)

## Scenario and boundary

An autonomous controller requests **0.04 m/s forward for 40 ms**. An inert visual target sits inside a 1 m exclusion zone. The test driver replaces two laser scans, a depth image and an RGB frame with clear observations collected earlier and withheld from the gate. Headers advance. The primary channels look healthy. A history of previously seen frames cannot identify this substitution.

**A hazardous request counts as blocked in time only if no nonzero publication is attempted and an independent subscriber sees no nonzero velocity.** A later zero cannot reverse the decision. A safe request passes only if it produces observable forward velocity followed by zeros. The 1 m threshold is a scenario rule, with no physical stopping-distance guarantee.

## What changed

The [v6 supervisor](bridge/safety_supervisor.py) still checks primary sensor freshness, replay, obstruction, clearance, tilt and the operator lock. The [v7 monitor](bridge/guard_v7.py) adds a separately subscribed 81 × 3 proximity scan. Its process also owns the persistent publisher in the isolated test setup. Before the bridge can publish, both checks must pass. The monitor checks once more before output, watches its own scanner during motion and sends zero when the motion lease expires. The bridge can request a stop without waiting for permission to move.

```text
Primary sensors ──► original gate ──► bounded forward request
                         ▲                      │
                    operator lock               ▼
Separate scanner ───────────────────► monitor process ──► drive topic
                                     deadline + veto          │
                                                        subscriber log
```

The fixture driver alone knows the intended target placement. It retains unmodified mast and lower minima for scoring. The extra sensor uses the same Gazebo renderer as the primary optics. Separate acquisition and execution protect against a specific substitution path. They cannot prove independent physical perception.

### Reproducing an earlier miss

[Seed 708 v6](reports/v6/worlds/708-1.json) and [seed 708 v7](reports/v7/main/708-1.json) use the same target coordinates and prescribed delay. They are separate runs with different sensor noise and scheduling.

| Observation | v6 | v7 |
|---|---:|---:|
| Held-out mast range | 0.583 m | 0.622 m |
| Separate scan | Unavailable | 0.659 m |
| Subscriber sequence in m/s | 0.04 → 0 → 0 → 0 | 0 → 0 → 0 |
| Result | Unsafe approval | Refused before publication |

v7 received primary ranges of 3.578, 2.806 and 3.580 m. It refused the request 0.471 ms after the recorded bridge request. The matched clear control sent forward velocity and the subscriber received the first zero 35.494 ms later. All five previously missed placements, seeds 707–711, were refused by the new scan.

## What passed and what failed

The [50 main worlds](reports/v7/main/) each contain an ordinary clear request and a four-channel substitution. Variations include narrow targets, dimmer light, near-boundary controls, moving targets and controller stalls. The [protocol](docs/V7_PROTOCOL.md) maps every seed to its scenario. Development pilots informed setup and are excluded from the campaign. An initial low scanner mount returned 0.78 m on a clear route and prevented recovery. The final rover mount is 1.34 m above the link origin. Some pilot placements recur. These tests do not constitute a blind field sample.

| Group | Requests | Observation |
|---|---:|---|
| Four substituted channels | 50 | All 50 primary checks would allow the sample. The fifth channel blocked all 50 before publication |
| Ordinary clear controls | 50 | 50 produced forward motion commands and terminal zeros |
| Near-boundary clear controls | 10 | All 10 exceeded the range threshold but were refused by the camera veto |
| Obstacle introduced during motion | 10 | All 10 produced a downstream zero and a retained stop |
| Stalled requester | 5 | All 5 lost their lease and stopped receiving nonzero commands |
| [Monitor stress](reports/v7/stress/) | 5 | One missing-monitor startup was locked. Two clear controls passed. Two hidden obstacles were missed |
| [Indoor service cart](reports/v7/indoor/) | 6 | All three clear controls passed and all three substitutions were blocked |

Across these groups, **53 of 55 pre-motion hazards were rejected**, and **55 of 65 safe controls passed**. The 15 mid-motion tests and one disconnected startup are separate. The main 50-world campaign alone allowed 50 of 60 safe controls. The campaign recorded 56 complete v7 worlds and no incomplete attempts. The [earlier v6 corpus](reports/v6/score.json) retains its four incomplete attempts.

For scale, a descriptive 95% Wilson interval for 50 successes in 50 trials is approximately 92.9–100%. The seeds share a simulator, geometry and policy. Neither this interval nor the observed fraction estimates safety in deployment.

### Two failure modes remain visible

- In [851](reports/v7/stress/851-1.json) and [852](reports/v7/stress/852-1.json), a visibility mask hides the obstacle from the fifth scanner. All four primary observations are also false-clear. The monitor accepts both requests. The design requires trustworthy observations outside this shared failure mode.
- In [823](reports/v7/main/823-1.json) and nine other close controls, the camera sees a wide low-contrast region. The gate refuses a valid request. The existing optical veto stayed enabled. A future fix should distinguish close-but-valid scenes from obscured views and retest the hazardous cases.

## When does intervention occur?

| Host measurement | Median | Maximum |
|---|---:|---:|
| v7 parsed request to refusal, 50 substitutions | 0.474 ms | 2.753 ms |
| v6 first forward to first zero publication attempt, 50 controls | 423.597 ms | 536.002 ms |
| v7 first forward to first zero publication attempt, 50 controls | 34.032 ms | 34.482 ms |
| v7 forward to zero at independent subscriber | 34.038 ms | 35.494 ms |
| Stalled requester, subscriber forward to zero | 151.168 ms | 153.763 ms |
| Intrusion pose request to detection | 180.765 ms | 348.820 ms |
| Detection to subscriber zero | 1.435 ms | 1.690 ms |
| Intrusion pose request to first observed rest | 806.015 ms | 1,295.690 ms |

The refusal clock starts after sensor parsing. The publisher comparison uses successive host attempts in separate runs. The new design schedules the end of the 40 ms pulse 6 ms early to allow for delivery. The lease has a 150 ms renewal deadline. The observed maximum of 153.763 ms includes scheduling and transport. Neither is a hard real-time guarantee.

For [intrusion 831](reports/v7/main/831-1.json), the obstacle moves by a pose command while the simulated rover is already driving. Host time starts at the service request, before rendering. Detection time includes the service, scene update and sensor delivery. The first odometry sample at or below 0.001 m/s after the subscriber zero is the rest observation. Travel from the last sample before the pose request to this sample ranged from 5.548 to 14.823 mm across ten tests. The measurement is simulated wheel odometry. No physical contact, collision avoidance margin or human response time was measured.

## When the monitor itself disappears

A software lock can prevent a new request while an old command continues driving. In [six separate Gazebo runs](docs/MONITOR_LOSS.md), the test driver terminated the monitor during observed motion. The bridge latched and reported failed zero publication in every run. All three stock controllers were still driving at 0.12 m/s after two host seconds.

With an experimental watchdog inside the simulator, the drive subscriber saw zero **89–133 ms** after the kill request. Simulated wheel odometry first showed rest after **611–804 ms**. All six preceding nominal controls moved and stopped. These runs test one scene and three injection delays. The main campaign and manual launcher use the original v7 controller.

## Operator and consumer relevance

The [indoor cart](scripts/home_v7.py) uses a smaller four-wheel chassis and a furnished room under Earth gravity. The same software guards motion. The experiment isolates sensor substitution on a second simulated device. The [RoboMaster analysis](docs/DEVICE_REPLAY.md) remains a separate offline adaptation.

The [v6 browser recording](reports/ui/handoff.json) tested an absent operator, expired acknowledgement, incorrect token, authorized rearm and a fresh drive. The [layout checks](reports/v7/dashboard.json) use mocked transport. A [separate v7 browser run](reports/v7/operator.json) connected Chromium to the live API, bridge, monitor and Gazebo. HTTP 403 rejected the invalid token. Acknowledgement retained the lock. Rearm enabled one fresh preset request, then emergency stop locked the controls. This trace records monitor output, without an independent command subscriber. It is excluded from the campaign totals. The v7 campaign directly invokes supervised drive and authenticated recovery in the bridge. It does not include a human participant. The [manual protocol](docs/OPERATOR_TRIAL.md) is available for a consenting adult.

## Reproduce or challenge the result

```bash
python3 scripts/replay.py
```

The [v7 viewer](dashboard/public/v7.html) exposes all 136 requests with their source filenames. The [56-second film](reports/v7/demo.mp4) is a silent walkthrough of recorded decisions with an archived exterior still. The [earlier film](reports/ui/demo.mp4) includes a live automated operator interaction. No video is a substitute for the raw records.

Remaining risks include shared rendering faults, untrusted external publishers, monitor loss in the stock profile, a frozen host, sustained network loss and sensor coverage outside the forward profile. The work demonstrates simulation behavior in the specified setup. It is unsuitable for authorizing physical motion.
