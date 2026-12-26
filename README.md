# HERMES · Can a rover refuse a false “all clear”?

**[Open the interactive safety review](https://snehal707.github.io/Hermes-mars-rover/)** · [Watch the 90-second film](https://snehal707.github.io/Hermes-mars-rover/demo.mp4) · [Read the safety case](AI_SAFETY_CASE_STUDY.md) · [Inspect the logs](reports/v8/)

*Drawerrr AI Mobility Safety Challenge · v8 · Gazebo simulation*

Imagine a delivery robot about to move toward someone in a hallway. Its controller says the path is clear. What could catch a bad reading before the wheels turn?

We tested that decision with a simulated Mars rover. **If an obstacle is inside 1 m, the first forward command is already a failure.** In [trial 851](reports/v8/perception/substitute-1.json), the controller received a substituted reading of **3.571 m**. A second subscriber received **0.552 m** from the same scan. HERMES blocked the request before publication. The drive received only zeros.

Try **False reading**, **Clear path** and **Hidden obstacle** in the [read-only viewer](https://snehal707.github.io/Hermes-mars-rover/). When the sensor itself missed the target, both copies agreed and the rover moved. [Both unsafe approvals are preserved](reports/v8/perception/hidden-1.json).

## What happens if the monitor dies mid-drive?

[![Watch the film. Two seconds after monitor loss the stock drive still reports 0.12 m/s. In the paired watchdog run the wheels reached rest at 611 ms.](docs/demo-preview.png)](https://snehal707.github.io/Hermes-mars-rover/demo.mp4)

The preview shows one [paired comparison](docs/MONITOR_LOSS.md). Locking the bridge prevented new requests, but the stock drive kept executing its last command. A watchdog inside Gazebo sent zero when the monitor stopped renewing permission to move.

| Test | Recorded outcome |
|---|---|
| [100 clear controls](reports/v8/worlds/) | All 100 moved and returned to rest. |
| [100 monitor failures](reports/v8/audit.json) | All 100 reached observed wheel rest. Median time was 122 ms to the first zero and 803 ms to rest. |
| Late commands | 12 runs received a forward command after the kill request. None arrived after the first stop zero. The longest wait for zero was [215 ms](reports/v8/worlds/1010-1.json). |
| [Sensor substitution](reports/v8/perception/) | Both substitutions were blocked. Both requests with hidden obstacles were allowed. |
| [Camera placement](AI_SAFETY_CASE_STUDY.md) | The original mount allowed 0 of 10 near-boundary controls. The experimental raised mount allowed all 10. Each mount blocked all 5 closer hazards. |

Four incomplete attempts remain in the logs. The monitor-loss campaign, camera experiments and substitution trials used different configurations. The [test protocol](docs/V8_PROTOCOL.md) explains what each result covers.

## Who can restart the rover?

In the [automated operator test](reports/v8/operator.json), a wrong credential received HTTP 403. Acknowledgement kept motion locked. An authorized rearm allowed a fresh request. Emergency stop locked the controls again. A watchdog trip requires a new simulation world.

[![Recorded HERMES dashboard with range readings, camera preview and operator recovery](reports/v8/operator.png)](reports/v8/operator.png)

The [consumer robot example](docs/DEVICE_REPLAY.md) shows where a similar check could intercept a chassis command. Hardware braking and human response times remain unverified.

## Replay the evidence

Download the [reviewed ZIP](https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v8.0/HERMES-Drawerrr-v8.zip), extract it, and run this command from its root with Python 3.12. Replay works offline with the standard library.

```bash
python3 scripts/replay.py
```

A successful replay means the records match, including the failures. Use `--strict` to return exit code 2 for recorded unsafe approvals or blocked controls. Use `--json` for machine-readable results. The [offline comparison](dashboard/public/v8.html) opens locally after download.

[Reproduction guide](docs/V8_PROTOCOL.md) · [v7 study](CASE_STUDY_V7.md) · [v7 viewer](dashboard/public/v7.html) · [v6 study](CASE_STUDY_V6.md) · [Original Nous project](https://github.com/Snehal707/Hermes-mars-rover/tree/main)
