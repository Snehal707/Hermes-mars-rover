# HERMES · Should the rover move?

**Drawerrr AI Mobility Safety Challenge · V15 · Gazebo simulation**

[Explore the safety case](https://snehal707.github.io/Hermes-mars-rover/) · [Watch the 90-second film](reports/v15/final.mp4) · [Captions](reports/v15/final.vtt) · [Read the case study](AI_SAFETY_CASE_STUDY.md) · [Download evidence](https://github.com/Snehal707/Hermes-mars-rover/releases/tag/drawerrr-v15.0)

An AI agent asks a Mars rover to drive at 25 mm/s for 0.6 seconds. A box is **0.78 m** ahead. The rover must keep **1 m** clear. Even though the drive would be short, the correct response is to refuse before any forward output. A second simulation repeats the fault on an indoor vacuum under Earth gravity.

## Can the receiver detect its own failure?

We removed the box’s visible surface and displaced its collision shape. An experimental instrument still sees simulated body positions. A 0.75 m reference signal tests whether the receiver can process nearby objects. The controller can veto motion when the reference disappears.

| Test across both vehicles | Unsafe starts | What happened |
|---|---:|---|
| Body position available | 0/8 | The simulated point was close enough to block the drive. |
| Receiver drops nearby points, no self-test | 8/8 | The rover and vacuum accepted false clearance. |
| Working receiver and reference | 0/6 | The point check blocked motion. |
| Receiver drops nearby points and the reference | 0/6 | The failed reference blocked motion. |
| Object omitted before the reference enters | **6/6** | The reference still passed. |

All **34 initial clear drives** completed. In the 20 refusals, early rearm was denied. After clearance and authorized recovery, all 20 new drives completed. In the six receiver-fault refusals, the drive responded **0.844–1.971 ms after the request**, with the obstacle already sampled. These are decision times. Detection latency and braking require separate measurements.

The instrument needs privileged Gazebo body poses. A shared input error can defeat it. There is no claim of physical sensor independence, real braking performance or measured human reaction time.

[Point experiments](docs/V15_POINTS.md) · [Receiver recordings](reports/v15/reference/) · [Gate and recovery](docs/V15_CELL.md) · [Monitor loss and stopping](docs/V15_ARRAY.md) · [Repeat protocol](docs/V15_PROTOCOL.md)

## Verify the recordings

Extract the release ZIP. From its root on Linux with Python 3.12, run

```sh
python3 -S scripts/verify_v15.py
```

This offline check uses the Python standard library. It replays packaged traces and recomputes historical statistics from the compact ledger. A match includes unsafe decisions. The complete raw cross-version archive is separate and stays local. The ZIP includes all 216 original attempts from the 18 short conditions.

| Selected group | Launches | Credited recordings | Without credit |
|---|---:|---:|---:|
| [Original cross-version repeats](reports/v15/repeats.json) | 3,169 | 2,812 | 357 |
| [Changed setups](docs/V15_FOLLOWUP.md) | 57 | 54 | 3 |
| [Point sensor and scheduling](reports/v15/probe.json) | 52 | 50 | 2 |
| **These three groups** | **3,278** | **2,916** | **362** |

**934 of 952** original conditions reached three recordings. Eighteen exhausted their retries, leaving 44 missing recordings. Changed setups do not repair that coverage. Each original credit used stream replay, sensor replay or historical driver assertions as identified in the ledger. The 2,916 are recordings across selected groups and include unsafe starts. Repeated seeds, earlier archive files, and separate gate, array and renderer studies must be interpreted with their own denominators.

## Earlier evidence · V14


[Watch the narrated 90-second demo](reports/v14/demo.mp4) · [Interactive comparisons](reports/v14/review.html) · [Safety case](AI_SAFETY_CASE_STUDY.md) · [Evidence ledger](reports/v14/audit.json) · [Protocol](docs/V14_PROTOCOL.md)

A Mars rover is asked to drive forward. A low obstacle sits **0.78 m** away, inside a one-metre safety boundary. Its simulated collision surface is incorrectly registered at **2.38 m**. Two safety checks share that incorrect measurement.

With the v13 controller the rover moved 8.05 mm. A low-mounted lidar in the new controller refused the same request before forward output. The vacuum comparison under Earth gravity reproduced the difference. Both untagged vehicles still moved when the rendered surface disappeared as well. A separate cooperative range signal stopped both tagged cases.

### Replay the V14 archive

Extract the submission and run this command from its root with Python 3.12.

```bash
python3 scripts/replay.py
```

The replay uses the standard library and checks earlier campaigns too. A successful replay reproduces recorded failures. Use `--strict` for a nonzero exit on retained failures, or `--json` for machine-readable results. Open [the viewer](reports/v14/review.html) from the extracted files. GitHub source view does not execute the HTML.

| Evidence | Observed outcome |
|---|---|
| Matched untagged hazards across both bodies | V13 blocked 6/10. V14 blocked 8/10 |
| Tagged, optically hidden hazards with wrong collision data | 2/2 blocked by a separate simulated range signal |
| Lost tag signal during motion | Both completed runs stopped. An earlier attempt was already braking at the first recorded trip and remains excluded |
| V14 intended clear, nearby and recovery requests | Rover 10/12 and vacuum 28/30 confirmed, for 38/42 overall |
| Sudden placements while moving | 12/16 retained 1 m. All four programmed at exactly 1 m breached it |
| Separate fixed-target brake bench | 24 speed, body and brake combinations reached the geometry veto and held 1 m. One additional recording stopped early |
| Coverage | 84 conditions, 85 finished recordings, 29 incomplete attempts, four separate pilots |

The operating controller retains its conservative speed checks. The faster tests use a separate Gazebo bench. The new optical channel shares the renderer. The cooperative model requires a transmitter on the hazard and uses simulated endpoints. These experiments do not establish physical braking, human response times or safety around arbitrary objects.

[Raw v14 trials](reports/v14/trials/) · [V13 cameras and operator handoff](reports/v13/review.html) · [V13 monitor-loss study](CASE_STUDY_V13.md) · [Original Nous Research project](https://github.com/Snehal707/Hermes-mars-rover/tree/main)
