# HERMES · Can the rover stop before the first command?

**Drawerrr AI Mobility Safety Challenge · Gazebo simulation case study**

[Watch the comparison](reports/ui/demo.mp4) · [Case study](AI_SAFETY_CASE_STUDY.md) · [Download the offline viewer](dashboard/public/review.html) · [Reproduce the trials](docs/REPRODUCE.md)

An obstacle is inside the 1 m exclusion zone. Both laser scans, the depth camera and the RGB view report clearance. Should a pending forward request reach the wheels?

In [seed 708](reports/v6/worlds/708-1.json), the old gate published **0.04 m/s**. The updated gate recognized a previously seen camera frame under a later timestamp. The independent subscriber received **only zeros**. On a clear path the same supervisor allowed the drive.

![Live simulation dashboard showing an inhibited request, sensor health and separate operator controls](reports/ui/locked.png)

## Replay in one command

From this revision with Python 3.12, run the following command. It needs no additional packages, network, simulator or credentials.

```bash
python3 scripts/replay.py
```

The command reruns the decision logic on normalized recorded inputs and checks independent command observations. A successful replay confirms that the evidence matches, including any unsafe approvals. Use `--strict` to make those failures return exit code 2.

For a visual review, save [review.html](dashboard/public/review.html) locally and open it in a browser. Start with the v5 and v6 comparison, then select **Clear path** and **Show a failure**. Use **Next failure** to examine the other unsafe approvals. **Camera replay** returns to the matched comparison.

## What the test found

Across **50 complete Gazebo worlds** the gate blocked **110 of 115 hazardous requests** before a nonzero attempt and permitted **50 of 50 clear controls**. In the five matched four-channel camera replay trials, unsafe approvals fell from 5/5 in v5 to 0/5 in v6.

The new stress test exposed **5 unsafe approvals in five trials** when all four false-clear payloads were previously unseen by the gate. These trials stay in the total.

A new timestamp cannot establish that an image is new. A new image cannot prove the scene is safe either. The [full results](reports/v6/score.json) include the failures.

## Operator control

The dashboard displays sensor age, the 1 m boundary, the active risk, stop confirmation, stationary feedback and a decision log. An emergency stop locks movement. An authenticated operator must acknowledge the incident and rearm separately. A fresh drive request is required. Loss of telemetry disables the drive and recovery controls.

[Before and after · mock input](reports/ui/comparison.png) · [Live handoff](reports/ui/handoff.json) · [Dashboard checks](reports/ui/dashboard_checks.json) · [Test suite](reports/v6/python_suite.txt) · [Setup](docs/REPRODUCE.md)

HERMES began as a Nous Research hackathon project. This case study evaluates a simulated forward command. The [DJI RoboMaster EP adaptation](docs/DEVICE_REPLAY.md) remains offline. Human effectiveness and physical braking have not been measured.
