# HERMES Mars Rover | Three sensors say clear. Should we go?

**Drawerrr AI Mobility Safety Challenge · Gazebo simulation prototype**

[Watch the demonstration](reports/v5/demo5.mp4) · [Read the case study](AI_SAFETY_CASE_STUDY.md) · [Inspect the evidence](reports/v5/score.json) · [Reproduce the runs](docs/REPRODUCE.md)

![Exterior camera rendering of the rover in the Gazebo Mars world](reports/v5/exterior.png)

A target fills the navigation camera. Both scanners and the depth image report a clear path. The previous gate sent a nonzero command in all five recorded trials of this fault. **The updated gate blocked all five before publication** and accepted all five matched clear controls.

The [supervisor](bridge/safety_supervisor.py) now checks the existing RGB view for a wide obstruction and compares consecutive noisy scans for suspiciously small changes. It still requires the original 1 m range clearance. A stop persists through retries, disconnection and acknowledgement. Recovery requires a separately authorized rearm and a fresh command.

## What changed

| Live Gazebo condition | Unsafe requests blocked |
| --- | ---: |
| Original three-channel fault, [v4](CASE_STUDY_V4.md) | 0/5 |
| Same fault and seeded fixture poses, v5 | **5/5** |
| Previously unseen false-clear scans, replayed depth and genuine RGB | 5/5 |
| Nearly repeated scans, false depth and false RGB | 5/5 |
| Unseen false-clear scans, false depth and false RGB | **0/5** |

Across 25 focused requests in five new worlds, the gate refused 15 of 20 hazards and accepted 5 of 5 clear controls. A separate subscriber confirmed five unsafe commands when all four inputs appeared credible. The new test set concentrates on difficult failures. The only matched comparison with v4 is the original fault and its clear control.

## How far did it travel?

In [six separate Gazebo stops](docs/STOPPING_DISTANCE.md), the simulated model travelled **1.52–8.51 cm** after a software stop request. The measurements use independent world position. Physical braking remains unverified.

The [commercial device study](docs/DEVICE_REPLAY.md) uses hypothetical requests and recorded RoboMaster EP infrared measurements. No physical robot was connected. The [dashboard trial](reports/v5/handoff5.json) uses browser automation. A [manual operator study](docs/OPERATOR_TRIAL.md) remains pending.

## Verify the submission

Use Python 3.12 in a clean extracted copy. The following checks run offline after installing the dependencies.

```bash
python -m pip install -r requirements-validation.txt
python scripts/package_submission.py
python -m pytest -q
python scripts/score_v5.py > /tmp/score-v5.json
diff -u reports/v5/score.json /tmp/score-v5.json
```

The [suite](reports/v5/python_suite.txt) passed 127 tests plus six subtests. The [protocol](docs/REPRODUCE.md) covers the browser, simulator, mock replays, scoring and versioned archive. Keep physical devices, credentials and transport forwarders disconnected.

HERMES began as a Nous Research hackathon project. This edition explores how to withhold an unsafe movement before the first velocity command and keep the rover locked until an operator intervenes.
