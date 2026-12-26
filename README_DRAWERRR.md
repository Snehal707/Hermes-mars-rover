# HERMES · When the stop command never arrives

**Drawerrr AI Mobility Safety Challenge · v8 · Simulation evidence**

[Watch 90 seconds](reports/v8/demo.mp4) · [Open the offline comparison](dashboard/public/v8.html) · [Read the safety case](AI_SAFETY_CASE_STUDY.md) · [Inspect the logs](reports/v8/) · [Reproduce](docs/V8_PROTOCOL.md)

A rover can receive a legitimate command and keep driving after its safety monitor dies. In three stock Gazebo runs the bridge locked but wheel speed remained 0.12 m/s two seconds later. A watchdog in the simulator stopped the drive in all three comparisons.

**Verify the evidence** with Python 3.12 from a clean copy. No dependencies, simulator, network or credentials are needed.

```bash
python3 scripts/replay.py
```

The checker reports recorded failures too. Use `--strict` for a failing exit status or `--json` for machine-readable results. Download the HTML file before opening it. The read-only viewer includes the paired comparison, filters for all 100 new trials and the automated operator handoff.

| Question | Recorded result |
|---|---|
| Do ordinary controls move and stop? | 100/100 completed controls |
| What happens if the monitor dies? | 100/100 reached observed wheel rest. Median 803 ms |
| Can forward commands still arrive? | 12 runs after the kill request. None after the first stop zero |
| Can a substituted clear reading be caught? | 2/2 blocked before publication with a second subscriber |
| Can both subscriptions miss the target? | **2/2 unsafe approvals** with source blindness |
| Does camera position affect false stops? | 0/10 near controls passed at the original angle and 10/10 with the experimental raised mount |

Four incomplete attempts remain in the audit. The 100 worlds test monitor loss. Camera and subscriber comparisons are separate experiments. No physical validation or human performance claim is made.

![Recorded Gazebo dashboard](reports/v8/operator.png)

[Previous study](CASE_STUDY_V7.md) · [v7 viewer](dashboard/public/v7.html) · [v6 study](CASE_STUDY_V6.md) · [Original Nous project](https://github.com/Snehal707/Hermes-mars-rover/tree/main)
