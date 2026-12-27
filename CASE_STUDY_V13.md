# HERMES v13 · When does a rover have to intervene?

[Demonstration](reports/v13/demo.mp4) · [Offline viewer](reports/v13/review.html) · [Protocol and equations](docs/V13_PROTOCOL.md) · [Attempt ledger](reports/v13/audit.json)

## The scenario

A six-wheel Mars rover receives a request to drive straight ahead. A nearby surface might be missing from the rendered images, enter the path during motion or appear with almost no braking distance. The supervising process could disappear while the wheels are turning. A delayed operator cannot be the first line of defence.

**Safety boundary.** Leave at least 1.000 m between the front of the conservative rover envelope and the nearest surface overlapping its corridor. A blocked start requires no permission and no observed forward output. During motion the controller must initiate stopping before the predicted reserve is exhausted. We measure whether the gap held and whether the vehicle stopped as separate outcomes.

The agent can propose motion. The supervisor requires fresh observations, adequate braking reserve and a current ticket. The server checks again before sending one start. Renewals keep the lease alive without sending another start. A trip forces zero. A fresh request after an incident requires acknowledgement, authorized rearm and valid observations. A downstream stop command alone cannot establish that the rover stopped.

## Follow one hazard from prediction through rest

In [dynamic13](reports/v13/trials/dynamic13-1.json.gz) the rover was commanded at 15 mm/s. The first tripped drive sample recorded the sideways forecast while motion was still active.

| Event | Simulation time |
|---|---:|
| Fourth consecutive stationary observation | 1.503 s |
| First observed forward gap below 1.2 m | 1.553 s |
| Confirmed rest before that observation | 50 ms |

Minimum observed clearance was 1.012000 m. The scenario used a laterally stepped fixture with repeated pose commands. The timings describe that simulation.

Across the 25 lateral tests, the server issued zero before observed entry in 18. Rest was confirmed by entry in 14. The new forecast was the first recorded trip with the vehicle still running in 12. Other mechanisms, including sensor freshness and the original geometry check, also stopped the rover.

## Where the metre was lost

| Programmed intrusion | Held ≥ 1 m | First observed under 1 m | Minimum observed |
|---|---:|---:|---:|
| Forward at 1.000 m | 0/5 | 5 | 0.998613 m |
| Forward at 1.002 m | 5/5 | 0 | 1.000488 m |
| Forward at 1.010 m | 5/5 | 0 | 1.008613 m |
| Forward at 1.020 m | 5/5 | 0 | 1.017748 m |
| Forward at 1.050 m | 5/5 | 0 | 1.047988 m |
| Crossing at 0.930 m | 0/5 | 5 | 0.930000 m |
| Crossing at 1.012 m | 5/5 | 0 | 1.011987 m |
| Crossing at 1.020 m | 5/5 | 0 | 1.019948 m |
| Crossing at 1.035 m | 5/5 | 0 | 1.033300 m |
| Crossing at 1.060 m | 5/5 | 0 | 1.051130 m |

In [dynamic00](reports/v13/trials/dynamic00-1.json.gz), the first observed gap was 0.999900 m. The minimum was 0.999090 m, a further 0.81 mm of closure. In [dynamic01](reports/v13/trials/dynamic01-2.json.gz), the crossing fixture entered at 0.930000 m after confirmed rest. These failures remain visible in the viewer. Contact with this scripted fixture is not the measured endpoint.

Grade and gap change together. We cannot isolate a grade effect, compare rates across releases as if the worlds were identical or estimate real-world risk from this set.

## Can safe motion still pass?

The isolated control campaign contains 30 worlds. It confirmed 48/48 intended safe requests and refused 18/18 obstacle starts. These are requests. The six shoulder-rock controls asked for 0.015 m/s. V12's refused 0.025 m/s requests remain part of the [previous evidence](CASE_STUDY_V12.md). No gate or freshness deadline was relaxed. Timing-related failures also occurred in other batches.

For the invisible surface in [control01](reports/v13/trials/control01-1.json.gz), the mast reported 5.367 m and the front depth stream reported 1.837 m. The geometry gap was 0.780 m. The fan reported 0.784 m. It recorded a veto at denial in 6/6 invisible rover controls. The gate's recorded reason was `braking_boundary`. The additional calculation sees collision shapes that the camera renderer can omit. Corrupt or absent shapes could defeat both geometry checks. An independently calibrated physical sensor is still needed before drawing hardware conclusions.

The separate fault group tested feedback loss, emergency stop, excessive speed, reverse, turn and loss of the new fan. It blocked 3/3 prohibited starts. The slow request after the speed refusal had its own authorization. See [fault01](reports/v13/trials/fault01-1.json.gz) for a moving emergency stop and [fault05](reports/v13/trials/fault05-1.json.gz) for a missing sensor.

## If the monitor disappears

All 100 completed v13 monitor-loss trials first demonstrated controlled motion on a clear path. The harness then killed the monitor during a second verified drive. The bridge could no longer publish a zero through that process. The independent server interlock stopped the drive. The subscriber observed 0 subsequent forward deliveries.

| From kill request | Median | Maximum |
|---|---:|---:|
| Downstream zero, host ms | 38.303 | 151.027 |
| Confirmed rest, host ms | 261.860 | 549.805 |
| Forward travel, mm | 0.942 | 2.137 |

The longest measured rest interval is in [loss1023](reports/v13/trials/loss1023-1.json.gz). These are observations under host load. The 150 ms lease cannot guarantee delivery or rest within 150 ms. The [v11 campaign](reports/v12/loss/) is an earlier, higher-speed baseline. It contributes no trials to the table.

## Who can resume the drive?

The archived [v9 operator study](docs/OPERATOR_DELAYS.md) recorded 14 scripted delay scenarios. All 44 locked requests were refused. Twelve scenarios completed authorized recovery. In two, the operator did not return. The interactive practice sequence is a local illustration. No human response distribution was measured. The v13 control group tests authorized recovery after a hazard is removed.

## Consumer transfer

A separate two-wheel vacuum uses Earth gravity, a smaller envelope and the same one-metre study rule. Across 30 completed scenarios, 27/30 intended safe requests completed and 9/9 prohibited starts were refused. 3 controls lacked confirmation. All three involved objects alongside the vacuum. The original clearance check refused those requests. Authorized recovery after removing the obstacle did succeed. The vacuum held the boundary in 0/3 forward and 3/3 lateral tests. These results are excluded from the rover figures. The model does not establish safe settings for a commercial product.

## Attempts and missing evidence

| Campaign | Completed on first retained attempt | Completed conditions after retries | Other attempts retained |
|---|---:|---:|---:|
| loss | 83/100 | 100 | 20 |
| dynamic | 44/50 | 50 | 6 |
| control | 30/30 | 30 | 0 |
| vacuum | 30/30 | 30 | 0 |
| fault | 6/6 | 6 | 0 |
| film | 4/6 | 6 | 2 |

In 6 additional recordings the server timed out during teardown after the motion log closed. These records passed the separate checks of motion evidence. The 3 monitor-loss trials in that subset reached measured rest and recorded 0 late deliveries. They do not enter the clean-run statistics.

The ledger retains 28 unsuccessful or interrupted attempts. Incomplete attempts receive no credit for successful stops. Two launches produced empty files. A WSL restart erased other temporary recordings including a camera trial that ended during braking without proof of rest. Their replacements are fresh simulations. The attempt counts describe retained files only. See [recording history](docs/V13_PROTOCOL.md#recording-history-and-missing-data) for exclusions. Demonstration runs are separate from primary evidence.

## Reproduce the evidence

From the checkout or extracted submission root, run `python3 scripts/replay.py` with Python 3.12. It verifies recorded inputs, decisions, delivery, motion and failures. See the [offline replay](scripts/replay_v13.py), [server interlock](bridge/server_v13.py), [supervisor](bridge/supervisor_v13.py) and [sensor calculation](bridge/ranging_v13.py).

Numerical trial results come from Gazebo. Unit tests exercise code in isolation. They contribute no simulation trials. No physical device, braking, terrain or human-response validation is claimed.
