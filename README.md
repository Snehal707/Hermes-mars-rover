# HERMES v10 · Can the rover stop if its monitor dies?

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
