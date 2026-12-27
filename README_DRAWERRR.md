# HERMES · Can a Mars rover keep a metre clear?

**Drawerrr AI Mobility Safety Challenge · V13 · Gazebo simulation**

[90-second demonstration](reports/v13/demo.mp4) · [Interactive replay](reports/v13/review.html) · [Safety case](AI_SAFETY_CASE_STUDY.md) · [Raw trials](reports/v13/trials/) · [Engineering protocol](docs/V13_PROTOCOL.md)

A rover is moving when an obstacle crosses its path. The safety system has to decide when to brake, hold the stop if the operator is away and still let a clear drive finish.

In [dynamic13](reports/v13/trials/dynamic13-1.json.gz), the new side-range check tripped while the rover was moving. The chassis and all six wheels reached confirmed rest **50 ms before the first observed corridor entry** in simulation time. In [dynamic01](reports/v13/trials/dynamic01-2.json.gz), the test obstacle entered inside the one-metre boundary after the rover stopped. That still counts as a breach.

[![Gazebo exterior, onboard RGB, depth and measured rover motion](reports/v13/preview.png)](reports/v13/review.html)

## Results from the current rover profile

| Test | Recorded result |
|---|---|
| Hazardous starts in the control campaign | 18/18 blocked before motion |
| Intended clear and recovery requests in that campaign | 48/48 completed with measured rest |
| Monitor killed during verified motion | 100 stopped, 0 late forward deliveries |
| Worst observed host delay after the kill request | 151.027 ms to downstream zero, 549.805 ms to confirmed rest |
| Sudden appearances holding at least 1 m | 20/25 |
| Lateral crossings holding at least 1 m | 20/25 |

The monitor losses are fresh **v13** runs. We kept 20 unsuccessful or interrupted monitor attempts. A WSL restart erased some temporary logs. Those observations are excluded, and the replacement runs have new evidence. [See recording history](docs/V13_PROTOCOL.md#recording-history-and-missing-data).

A separate vacuum study confirmed 27/30 intended safe requests in completed scenarios under Earth gravity. It retained the one-metre gap in all three lateral crossings and breached it in all three sudden placements at exactly 1.000 m. [Inspect all groups and retries](reports/v13/audit.json).

## Replay in one command

From the extracted submission or v13 checkout, run this command with Python 3.12.

```bash
python3 scripts/replay.py
```

Replay runs offline with the standard library. It verifies the evidence, including the failures. Use `--json` for machine-readable output. Use `--strict` to return exit code 2 for retained safety or availability failures.

Open [reports/v13/review.html](reports/v13/review.html) locally for the interactive version. GitHub's source view does not execute HTML. Select **Braking** to compare entry and rest, **Operator** to practice the recovery sequence or **Evidence** to filter for breaches and incomplete runs. [Video captions](reports/v13/demo.vtt) are included.

## Scope

The experiments use scripted requests at the AI drive boundary. The additional range model can detect some obstacles hidden from rendered sensors because it uses simulator collision data. It shares that dependency with the final guard. The measurements do not establish physical braking performance, human response times or safety outside the tested worlds.

[Original Nous Research project](https://github.com/Snehal707/Hermes-mars-rover/tree/main) · [Archived v12 case and previous studies](CASE_STUDY_V12.md) · [Reproduce the simulation and film](docs/V13_PROTOCOL.md)
