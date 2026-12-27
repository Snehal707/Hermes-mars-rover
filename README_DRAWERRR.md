# HERMES v12 · Can a Mars rover keep a metre clear?

**Drawerrr AI Mobility Safety Challenge · Local review candidate · Gazebo simulation**

[Watch the 90-second demo](reports/v12/demo.mp4) · [Open the interactive replay](reports/v12/review.html) · [Read the protocol](docs/V12_PROTOCOL.md) · [Inspect the audit](reports/v12/audit.json)

A six-wheel Mars rover is moving when the simulator places an obstacle about 20 mm beyond its one-metre safety boundary. In the earlier trial, the rover crossed the boundary by **22.5 mm**. In the new trial, it stopped with **17.6 mm to spare**.

The rover now limits speed before an obstacle appears. A wide depth camera checks the shape of the path. The controller still requires every existing safeguard to agree before starting, and checks the wheels and chassis before reporting a completed move.

| Minimum clearance after a requested 1.020 m insertion | V11 at 0.150 m/s | V12 at 0.025 m/s |
|---|---:|---:|
| Mars rover | 0.977452 m | **1.017620 m** |
| Indoor vacuum, separate transfer test | 0.976455 m | **1.017370 m** |

These are individual runs. V12 travelled at one-sixth the speed and used a different obstacle placement mechanism. The experiment cannot isolate the effect of the camera. The vacuum tests the same safety logic on a smaller simulated robot under Earth gravity.

## Where the protection worked and where it fell short

Some of the [50 primary recordings](reports/v12/terrain/) include multiple requests. Two additional attempts ended early.

- **14 of 14 prohibited requests were denied before motion.** Nine involved obstacles, three exceeded the speed reserve and two involved unsupported directions. Six startup locks are separate.
- **22 of 28 clear or recovered requests completed.** Four recoveries ended without confirmation. The rover also refused a clear path beside a rock and the vacuum refused a pass beside a fixture.
- **15 of 17 sudden forward insertions kept at least 1 m clear.** In the other two, the first sample was already inside the boundary. A separate lateral crossing reached 0.929024 m.
- **Invisible objects remain a weakness.** The depth camera flagged all seven visible offset and edge hazards and missed both hidden ones. Gazebo collision geometry triggered both refusals. A physical robot cannot assume that access.

The [separate v11 monitor-loss study](reports/v12/loss/) recorded 0 trials with a late forward delivery across 100 completed monitor terminations. All 100 reached observed rest. The study retains 19 incomplete attempts. These runs exercised the earlier interlock at higher speeds.

## Verify the evidence

Extract the submission and open [review.html](reports/v12/review.html) in a browser. Choose the rover and 1.020 m, then select 1.000 m to see the failure. To check the recordings and regenerate the decisions offline, run the following from the project root with Python 3.12.

```bash
python3 scripts/package_submission.py
python3 scripts/replay.py
```

Replay verifies the recorded failures too. Strict mode returns status 2 because those failures remain. The [nine diagnostic repeats](reports/v12/isolated/) are reported separately. This experimental profile supports straight forward motion in generated worlds. No physical braking, real-device performance or human reaction time has been validated. The [published v10 site](https://snehal707.github.io/Hermes-mars-rover/) covers an earlier release.

[Read the safety case and limitations](AI_SAFETY_CASE_STUDY.md)

## Archived v11 study · Can a Mars rover prove it stopped?

**Drawerrr AI Mobility Safety Challenge · Local Gazebo study · Simulation only**

[Open the offline study](reports/v11/review.html) · [Inspect the measurements](reports/v11/audit.json) · [Reproduce v11](docs/V11_PROTOCOL.md) · [Published v10 viewer](https://snehal707.github.io/Hermes-mars-rover/)

A Mars rover requests a forward drive. Its sensors report a clear path, but an obstacle sits inside its path. Can the rover refuse before the first command? Once a drive starts, can it measure the remaining distance and verify that the chassis actually stopped?

The new simulation profile checks collision geometry as well as sensor reports. It requires request-matched evidence of wheel and chassis motion, a zero command and sustained rest before reporting completion. The six-wheel rover is the primary experiment. A separate indoor vacuum tests whether the same gate transfers to a smaller platform.

| V11 measurement | Mars rover | Indoor vacuum |
|---|---:|---:|
| Static hazards denied before motion, including two displaced origins each | 6/6 | 6/6 |
| Safe controls with confirmed motion and rest | 14/14 | 13/14 |
| Known fixed obstacles with at least 1 m retained | 7/7 | 7/7 |
| Closest gap after sudden insertion at 1.02 m | **0.977452 m** | **0.976455 m** |

**Both sudden insertions breached the one-metre margin.** At the same known starting distance both profiles refused the faster command, allowed a fresh slower request after recovery and stopped outside the boundary. One vacuum recovery tripped early. The [protocol](docs/V11_PROTOCOL.md) separates earlier interlock stops, native shutdown faults, 13 development attempts and nine repeat attempts from the 52 primary and fixed recordings.

## Verify the recording

Extract the package and open [review.html](reports/v11/review.html) locally. Select a profile and scenario and inspect the measured gap. [Read the safety case](AI_SAFETY_CASE_STUDY.md) for the known failure.

```bash
python3 scripts/replay.py
```

The standard-library replay checks the measurements and retained failures. Strict mode intentionally returns 2. The public video and website below cover the earlier v10 release.

## Archived v10 study · Monitor loss and visibility

**Drawerrr AI Mobility Safety Challenge · Gazebo simulation only**

**[Interactive v10 study](https://snehal707.github.io/Hermes-mars-rover/)** · [Watch 90 seconds](https://snehal707.github.io/Hermes-mars-rover/demo-v10.mp4) · [Download the review ZIP](https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v10.0/HERMES-Drawerrr-v10.zip)

[Compare all 100 pairs offline](reports/v10/review.html) · [Read the protocol](docs/V10_PROTOCOL.md) · [Inspect the audit](reports/v10/audit.json) · [Open the safety case](AI_SAFETY_CASE_STUDY.md)

A rover is moving down a clear path when its motion monitor exits. A second test hides a nearby obstacle from all the rendered sensors. We measured what the drive received and when the wheels stopped.

| Monitor-loss outcome | v8 | v10 |
|---|---:|---:|
| Completed trials with a forward delivery after the kill request | 12/100 | **0/100** |
| Median time to first zero at the drive topic | 121.5 ms | **13.2 ms** |
| Median time to observed wheel rest | 803.0 ms | **629.8 ms** |
| Median travel from the last pre-kill odometry sample | 9.7 mm | **5.7 mm** |
| Completed clear controls with motion and a return to rest | 100/100 | 100/100 |
| Additional attempts without a completed injection | 4 | 14 |

In the [new simulation profile](bridge/interlock_v10.py), repeated permission messages keep the drive lease alive without sending more forward commands. A server-side process check detects monitor exit. The first zero came sooner in 100 matched runs. Wheel rest came later in 8. The 14 incomplete v10 attempts remain visible in the logs. The timing table covers completed injections only.

**The visibility fix has a limit.** An added simulated occupancy sensor blocked both historical hidden placements including [seed 851](reports/v10/perception/hidden-851-1.json) before publication. Shifting the model origin while leaving the surface in place caused **two unsafe approvals**, with [one positive drive delivery](reports/v10/perception/offset-852-1.json). The extra input depends on simulator scene information. No hardware, braking certification or participant study is claimed.

## Replay in one command

```bash
python3 scripts/replay.py
```

Use Python 3.12 in the project root or extracted review ZIP. No dependencies or network connection are needed. Open `dashboard/public/v10.html` locally to play the walkthrough or open `reports/v10/review.html` for the comparison and raw links. A successful replay reproduces the recorded failures too. Strict mode exits 2. The v9 website and video below describe the earlier release.

## v9 archive · Who can restart a stopped robot?

**[Open the v9 interactive review](https://snehal707.github.io/Hermes-mars-rover/v9.html)** · [Watch the 90-second film](https://snehal707.github.io/Hermes-mars-rover/demo-v9.mp4) · [Read the safety case](AI_SAFETY_CASE_STUDY.md) · [Download the verified ZIP](https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v9.0/HERMES-Drawerrr-v9.zip)

*Drawerrr AI Mobility Safety Challenge · v9 operator study · Gazebo simulation*

A delivery robot stops for a person in a hallway. The person walks away while the operator is distracted. Can the robot restart by itself?

[![Recorded simulation showing a refused drive request after acknowledgement](docs/v9-preview.png)](https://snehal707.github.io/Hermes-mars-rover/demo-v9.mp4)

## What if the operator looks away?

The rover stayed locked after the obstacle cleared in **14 completed Gazebo worlds**. Two trials received no operator response for over 16 seconds. Two more rejected expired acknowledgements. All 12 newly authorized controls moved and stopped. One incomplete attempt remains in the records.

[Read the delay study and research](docs/OPERATOR_DELAYS.md) · [Inspect the logs](reports/v9/worlds/) · [Download the offline exercise](docs/operator-practice-v9.html)

The updated dashboard adds optional sound and a persistent lock indicator. Automated tests verified browser behavior. No human response time or physical braking distance was measured. All delays were scripted. Acknowledgement alone never authorized a restart.

**[Replay an operator delay](https://snehal707.github.io/Hermes-mars-rover/v9.html#delays)** · Choose Distracted, Unavailable or Returns after expiry. Press Play events or select a numbered event. The timestamps follow the recorded host clock. The playback pauses between events for reading. Open Raw run to inspect the source JSON.

## What if the sensors miss the obstacle?

Imagine a delivery robot about to move toward someone in a hallway. Its controller says the path is clear. What could catch a bad reading before the wheels turn?

We tested that decision with a simulated Mars rover. **If an obstacle is inside 1 m, the first forward command is already a failure.** In [trial 851](reports/v8/perception/substitute-1.json), the controller received a substituted reading of **3.571 m**. A second subscriber received **0.552 m** from the same scan. HERMES blocked the request before publication. The drive received only zeros.

Try **False reading**, **Clear path** and **Hidden obstacle** in the [read-only viewer](https://snehal707.github.io/Hermes-mars-rover/v9.html). When the sensor itself missed the target, both copies agreed and the rover moved. [Both unsafe approvals are preserved](reports/v8/perception/hidden-1.json).

## What happens if the monitor dies mid-drive?

[![Watch the film. Two seconds after monitor loss the stock drive still reports 0.12 m/s. In the paired watchdog run the wheels reached rest at 611 ms.](docs/demo-preview.png)](https://snehal707.github.io/Hermes-mars-rover/demo-v9.mp4)

This v7 preview shows one [paired comparison](docs/MONITOR_LOSS.md). Locking the bridge prevented new requests, but the stock drive kept executing its last command. A watchdog inside Gazebo sent zero when the monitor stopped renewing permission to move.

| Test | Recorded outcome |
|---|---|
| [100 clear controls](reports/v8/worlds/) | All 100 moved and returned to rest. |
| [100 monitor failures](reports/v8/audit.json) | All 100 reached observed wheel rest. Median time was 122 ms to the first zero and 803 ms to rest. |
| Late commands | 12 runs received a forward command after the kill request. None arrived after the first stop zero. The longest wait for zero was [215 ms](reports/v8/worlds/1010-1.json). |
| [Sensor substitution](reports/v8/perception/) | Both substitutions were blocked. Both requests with hidden obstacles were allowed. |
| [Camera placement](AI_SAFETY_CASE_STUDY.md) | The original mount allowed 0 of 10 near-boundary controls. The experimental raised mount allowed all 10. Each mount blocked all 5 closer hazards. |

Four incomplete attempts remain in the logs. The monitor-loss campaign, camera experiments and substitution trials used different configurations. The [test protocol](docs/V8_PROTOCOL.md) explains what each result covers.

## Who can restart the rover?

In the [automated operator test](reports/v9/browser/operator.json), a wrong credential received HTTP 403. Acknowledgement kept motion locked. An authorized rearm allowed a fresh request. Emergency stop locked the controls again. A watchdog trip requires a new simulation world.

[![Recorded HERMES dashboard with range readings, camera preview and operator recovery](reports/v9/browser/operator.png)](reports/v9/browser/operator.png)

The [consumer robot example](docs/DEVICE_REPLAY.md) shows where a similar check could intercept a chassis command. Hardware braking and human response times remain unverified.

## Replay the evidence

From the root of this checkout or extracted package, run this command with Python 3.12. Replay works offline with the standard library.

```bash
python3 scripts/replay.py
```

A successful replay means the records match, including the failures. Use `--strict` to return exit code 2 for retained safety or availability failures. Use `--json` for machine-readable results. The [offline comparison](dashboard/public/v9.html) opens locally after download.

[Viewer and film reproduction](docs/OPERATOR_DELAYS.md#review-the-presentation) · [Published v8 release](https://github.com/Snehal707/Hermes-mars-rover/releases/tag/drawerrr-v8.0) · [Reproduction guide](docs/V8_PROTOCOL.md) · [v7 study](CASE_STUDY_V7.md) · [v7 viewer](dashboard/public/v7.html) · [v6 study](CASE_STUDY_V6.md) · [Original Nous project](https://github.com/Snehal707/Hermes-mars-rover/tree/main)
