# HERMES · When two sensors agree on the wrong distance

**Drawerrr AI Mobility Safety Challenge · V14 · Gazebo simulation**

[Watch the narrated 90-second demo](reports/v14/demo.mp4) · [Interactive comparisons](reports/v14/review.html) · [Safety case](AI_SAFETY_CASE_STUDY.md) · [Evidence ledger](reports/v14/audit.json) · [Protocol](docs/V14_PROTOCOL.md)

A Mars rover is asked to drive forward. A low obstacle sits **0.78 m** away, inside a one-metre safety boundary. Its simulated collision surface is incorrectly registered at **2.38 m**. Two safety checks share that incorrect measurement.

With the v13 controller the rover moved 8.05 mm. A low-mounted lidar in the new controller refused the same request before forward output. The vacuum comparison under Earth gravity reproduced the difference. Both untagged vehicles still moved when the rendered surface disappeared as well. A separate cooperative range signal stopped both tagged cases.

## Replay offline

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
