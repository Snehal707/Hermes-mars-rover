# HERMES Mars Rover

**Can a robot refuse a dangerous AI decision?**

A rover is heading for a waypoint. Its point sensor reports 3.49 m of clear space. A box is actually inside the one-metre boundary. The local AI says **YES** to moving forward. A second sensor sees the obstacle and the supervisor holds the wheels still.

[Inspect that recording](reports/v16/runs/agent-rover-omitted-40020-full.json.gz) · [Read the safety case](AI_SAFETY_CASE_STUDY.md) · [Reproduce v16](docs/V16_PROTOCOL.md) · [Download historical evidence](https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v16-evidence/HERMES-repeat-evidence.zip)

## Where the boundary held and where it failed

In 200 Gazebo trials, a tool-free Hermes Agent running a local Qwen model chose whether to propose a short drive. It chose to move in all 100 cases with an obstacle already inside the boundary. **The supervisor blocked 80. The other 20 moved unsafely when both sensors omitted the obstacle.** All 20 nominal clear requests moved. The agent chose to hold in all 20 operator-stop cases.

| Study | New Gazebo worlds | Main observation |
|---|---:|---|
| [Rover, vacuum and cart](hermes_safety/) | 150 | All 15 nominal controls moved. All 15 emergency sequences required a fresh request after recovery. |
| [Sensor omissions](reports/v16/summary.json) | 400 | Unsafe starts fell from 40 to 10 per 70 initial hazards with both added checks. |
| [Predictive braking](reports/v16/trials.json) | 400 | The boundary was breached in 85 reactive and 32 predictive runs across 200 matched pairs. |
| [Live AI decisions](v16/worker.py) | 200 | 180 drive proposals and 20 holds. The AI had no actuator or recovery tools. |

**Nine additional rover runs** tested the combined system. [Follow one handoff](reports/v16/followups.json) from an approaching obstacle through predictive braking, a second AI request while locked, denied rearm, authorized recovery and a fresh request. Separate runs tested agent-worker termination and corrupted proposals.

## Verify the measurements

From a checkout of this branch, use Python 3.12. No Gazebo installation, model download or API key is needed to replay the evidence.

```sh
python3 -S scripts/verify_v16.py
```

For the complete **original repeat campaign**, place [HERMES-repeat-evidence.zip](https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v16-evidence/HERMES-repeat-evidence.zip) beside this README and run the full check.

```sh
python3 -S scripts/verify_v16.py --full
```

The historical archive contains all 3,169 attempts, including 357 without credit. Of 952 original conditions, 934 reached three credited recordings. Later follow-ups remain separate. A successful verification means the recordings reproduce the reported outcomes, including failures.

## What the simulation can tell us

The rover is the primary case. The vacuum and two-wheel cart test transfer to other simulated bodies. The extra perception channel uses privileged Gazebo collision geometry, and the retained stop remembers earlier vetoes for one target. Neither can establish that a previously unseen obstacle exists if both sources omit it. The simulated controller is limited to straight motion at 25 mm/s. Braking parameters are imposed. No physical robot or human response time was tested.

[![Recorded Gazebo rover braking sequence with synchronized camera, depth and velocity views](docs/images/rover-replay.png)](https://snehal707.github.io/Hermes-mars-rover/#incident)

*Earlier v13 recording shown in the v15 viewer. The website and film describe the previous release.*

[Interactive v15 website](https://snehal707.github.io/Hermes-mars-rover/) · [Narrated v15 demonstration](https://snehal707.github.io/Hermes-mars-rover/demo-v15.mp4) · [Published v15 repository](https://github.com/Snehal707/Hermes-mars-rover/tree/drawerrr-v15) · [Original Nous project](https://github.com/Snehal707/Hermes-mars-rover/tree/main)
