# HERMES Mars Rover

**Keeping autonomous robots safe when AI gets it wrong**

An AI agent requests a short drive. The sensors report a clear path, but a box sits inside the rover’s one-metre safety boundary. Who can refuse the request? And if the safety monitor crashes while the rover is moving, what stops it?

HERMES separates the agent’s request from permission to move. A safety supervisor checks the request, a drive interlock can stop motion, and an operator controls recovery. For the **Drawerrr AI Mobility Safety Challenge**, we tested those safeguards in Gazebo with scripted requests at the AI command interface. The Mars rover is the primary case. A separate indoor vacuum simulation tests how the design transfers to a consumer robot.

[Explore the interactive replay](https://snehal707.github.io/Hermes-mars-rover/) · [Watch the 90-second demo](https://snehal707.github.io/Hermes-mars-rover/demo-v15.mp4) · [Read the safety case](AI_SAFETY_CASE_STUDY.md) · [Download the evidence](https://github.com/Snehal707/Hermes-mars-rover/releases/tag/drawerrr-v15.0)

[![Gazebo replay of the rover braking at 8.25 mm/s, with exterior, onboard and depth views beside the speed trace. The minimum clearance was 1.01811 m.](docs/images/rover-replay.png)](https://snehal707.github.io/Hermes-mars-rover/#incident)

*In this [v13 recording](reports/v13/trials/film1-2.json.gz), an obstacle appeared during motion. The first zero command appeared after 26 ms. The rover reached measured rest after 305 ms. Choose **Sudden appearance** in the [incident viewer](https://snehal707.github.io/Hermes-mars-rover/#incident) to step through the frames.*

## How HERMES controls motion

| Safety question | What HERMES does | Inspect the evidence |
|---|---|---|
| Can an unsafe request reach the wheels? | The supervisor checks clearance and sensor freshness. The drive checks permission again before forward output. | [Trace a request](https://snehal707.github.io/Hermes-mars-rover/#architecture) |
| Can several sensors be wrong together? | A reference signal can reveal a receiver fault. It can still miss an object lost earlier in the signal path. | [Compare sensor failures](https://snehal707.github.io/Hermes-mars-rover/#perception) |
| What if the monitor crashes? | The drive interlock commands zero. Wheel and chassis measurements show when motion actually ends. | [Compare stop times](https://snehal707.github.io/Hermes-mars-rover/#intervention) |
| Who can restart the rover? | Acknowledgement leaves the drive locked. Recovery requires safe readings, authorized rearm and a new request. | [Practice recovery](https://snehal707.github.io/Hermes-mars-rover/#handoff) |

## Replay the evidence locally

Extract the [v15 release ZIP](https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v15.0/HERMES-Drawerrr-v15.zip) and run this from its root on Linux with Python 3.12.

```sh
python3 -S scripts/verify_v15.py
```

The v15.0 ZIP preserves the original film and README. This branch and the website present the same evidence with an updated walkthrough and narration.

The replay uses the Python standard library and runs offline without Gazebo. It checks the packaged recordings and recalculates historical results from a compact ledger. **A successful replay reproduces the failures too.** To run new simulations, follow the [Gazebo protocol](docs/V15_PROTOCOL.md).

## When the sensors report a clear path

In the v15 experiment, the rover is stationary. A scripted request asks for **25 mm/s for 0.6 seconds**. A box is **0.78 m** ahead, already inside the **1 m** boundary. The drive must refuse before sending any forward command.

We removed the box’s visible surface and displaced its collision shape. An experimental sensor could still locate the box using Gazebo body positions. We then made its receiver drop nearby objects. To detect this fault, we added a known signal at 0.75 m. If the receiver loses that signal, the drive blocks motion.

[![Two rover trials with nearby returns suppressed. The rover traveled 5.98 mm with the self-test off and 0.00 mm with it on.](docs/images/receiver-comparison.jpg)](https://snehal707.github.io/Hermes-mars-rover/#perception)

*Two rover requests from the [v15 film](https://snehal707.github.io/Hermes-mars-rover/demo-v15.mp4) ([English captions](reports/v15/final.vtt)). Each plot spans its own request. Inspect the logs with the [self-test off](reports/v15/scatter/rover_drop-1.json.gz) and [self-test on](reports/v15/reference/rover_receiver-1.json.gz).*

### What the self-test caught and missed

A separate indoor vacuum simulation under Earth gravity repeated the rover experiment. The table combines both vehicles across [34 stationary hazard trials](docs/V15_POINTS.md).

| What the receiver saw | Unsafe starts |
|---|---:|
| Box detected using its simulated position | 0/8 |
| Nearby objects lost, self-test off | 8/8 |
| Box and reference detected | 0/6 |
| Nearby objects and reference lost together | 0/6 |
| Box omitted before the reference was added | **6/6** |

- **Intervention.** In the six receiver failures caught by the test, the drive refused within 0.844–1.971 ms of receiving the request. The obstacle had already been sampled. This interval excludes sensing and braking.
- **Safe motion.** All 34 initial clear drives completed. In all 20 blocked trials, the drive denied premature rearm. After clearance and authorized rearm, all 20 new drives completed.
- **Blind spot.** The self-test can only check the signal path it travels. If the object disappears earlier, the reference can still pass. Both vehicles moved in [all six such trials](reports/v15/reference/).

The additional sensor depends on privileged simulator positions. Physical sensor independence, real-world braking and human response times remain unverified.

## Stopping, recovery and earlier experiments

| Scenario | Recorded result | Explore |
|---|---|---|
| Safety monitor crashes during motion | All 18 rover runs reached rest with no late forward commands. The longest observed stop took 445 ms. | [Stop timing](docs/V15_ARRAY.md) |
| Operator tries to restart too early | The controller denied all 18 premature rearms. When both contacts falsely reported closed, all six hazardous drives started. | [Gate study](docs/V15_CELL.md) · [Practice recovery](https://snehal707.github.io/Hermes-mars-rover/#handoff) |
| Obstacle appears while moving | In v14, 12 of 16 trials retained one metre of clearance. Four breached the boundary. | [Braking and intrusions](docs/V14_PROTOCOL.md) |
| Two checks share the same incorrect distance | A low-mounted lidar improved blocked starts from 6/10 in v13 to 8/10 in v14. Both untagged vehicles still missed a hidden obstacle. | [Archived v14 viewer](https://snehal707.github.io/Hermes-mars-rover/v14.html) |

## How to read the counts

A recording earns credit when it passes the evidence checks for its study. A single recording can contain several requests, including unsafe starts. Repeating a seed checks consistency under similar conditions.

| Study | Launches | Credited recordings | Without credit |
|---|---:|---:|---:|
| [Original cross-version repeats](reports/v15/repeats.json) | 3,169 | 2,812 | 357 |
| [Follow-ups with changed setups](docs/V15_FOLLOWUP.md) | 57 | 54 | 3 |
| [Point sensing and CPU scheduling](reports/v15/probe.json) | 52 | 50 | 2 |
| **These three groups** | **3,278** | **2,916** | **362** |

**934 of 952 original conditions** reached three recordings. The other 18 exhausted their retries, leaving 44 recordings missing. The 54 follow-up recordings used changed setups and remain separate. Gate, array and renderer studies have their own counts.

The ZIP includes the [216 attempts from the 18 incomplete conditions](reports/v15/shortfall/runs/). The full raw cross-version archive remains local. The [replay guide](https://snehal707.github.io/Hermes-mars-rover/#reproduce) shows coverage by version and verification method.

## Code and project history

- [Safety supervisor](bridge/safety_supervisor.py) and [additional drive veto](bridge/scatter_v15.py)
- [Simulated position sensor](scripts/points_v15.py), [reference signal](scripts/reference_v15.py) and [recording checks](scripts/replay_probe_v15.py)
- [Original Nous Research hackathon project](https://github.com/Snehal707/Hermes-mars-rover/tree/main) and [earlier releases](https://github.com/Snehal707/Hermes-mars-rover/releases)
