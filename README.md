# HERMES Mars Rover | Stop before the first command

**[Drawerrr AI Mobility Safety Challenge](https://www.drawerrr.com/challenge/ai-safety-and-control/autonomous-mobility-physical-ai-safety) · Gazebo simulation prototype**

The lidar reports **5.32 m** of clear space. The depth camera sees an obstacle **0.59 m** away. A drive request arrives and the operator is looking away. What reaches the rover?

[Watch the 28-second demonstration](reports/v4/demo1.mp4) · [Read the case study](AI_SAFETY_CASE_STUDY.md) · [Reproduce the evidence](docs/REPRODUCE.md)

In the [recorded dashboard trial](reports/v4/handoff1.json), the supervisor refused the first command and an unattended retry. A separate subscriber saw only zeros until an automated operator acknowledged the incident, rearmed the rover and sent a **new** request. The dashboard showed the alert 1.52 s after the browser request marker. The gate had already blocked motion.

## What improved

The [original bridge](reports/v2/baseline.json) allowed motion when one sensor missed a target. A separate depth image blocked that fault. A repeated-scan check caught frozen lidar data. A lower-mounted scanner then caught the failure that remained when both mast channels reported false clearance.

| Test set | Hazardous requests blocked | Clear requests allowed |
| --- | ---: | ---: |
| Previous two-channel gate, five seeded worlds | 35/40 | 10/10 |
| Current gate, same seeds, poses, delays and fault order | **40/40** | **10/10** |
| Current gate, expanded test including all three channels falsely clear | **40/45** | **15/15** |

The expanded set includes the matched requests. **All five all-channel failures produced unsafe nonzero commands.** A gate that receives plausible false clearance from every channel cannot establish a clear path. The [score report](reports/v4/score.json) includes partial attempts separately. This experiment does not establish field reliability.

Two additional live trials passed [23 checks](reports/v4/live1.json) [each](reports/v4/live2.json). They covered startup lock, a visible obstacle, four sensor disconnections, an emergency stop during motion, denied recovery, authorized rearm and nominal travel. Across both pre-motion phases the topic subscriber received 48 zero commands and no nonzero commands.

## One device action

For a DJI RoboMaster EP, the proposed intervention precedes a forward chassis speed request. The [offline adapter](scripts/replay_robomaster.py) captures simulated calls in memory. A [separate analysis](docs/DEVICE_REPLAY.md) used 1,518 recorded infrared samples with hypothetical requests. The recordings contain no synchronized command intent. No physical device, braking distance or human response was tested.

## Verify locally

From the extracted root, use Python 3.12. These checks require no credentials, external services or hardware.

```bash
python scripts/package_submission.py
python scripts/score_evidence.py > /tmp/hermes-score.json
diff -u reports/v4/score.json /tmp/hermes-score.json
python -m unittest discover -s tests -p test_safety_supervisor.py -v
python scripts/replay_safety_cases.py --output /tmp/hermes-mock.json
python scripts/replay_robomaster.py > /tmp/hermes-device-mock.json
```

The [full suite](reports/v4/python_suite.txt) passed 109 tests plus six subtests, including the 23 standalone tests. Follow the [validation protocol](docs/REPRODUCE.md) for live Gazebo, dashboard and HTTP checks. Use a clean copy without real credentials, devices or transport relays. A [manual operator trial](docs/OPERATOR_TRIAL.md) remains pending.

HERMES originated in the Nous Research hackathon. This edition adds the [motion gate](bridge/safety_supervisor.py), [sensor bridge checks](bridge/sensor_bridge.py) and [operator recovery controls](dashboard/components/HazardAlert.tsx). The original hackathon demonstrations predate these tests.
