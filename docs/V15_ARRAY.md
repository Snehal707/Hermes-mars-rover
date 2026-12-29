# Can the rover stop when several sensors agree on false clearance?

**Gazebo simulation.** A vehicle with a one-metre safety boundary faces an untagged obstacle 0.78 m ahead. A rendering mask hides it from optical sensing, its collision shape is shifted forward and the passive model has no reflector for it. The earlier full-camera comparison and the newer rover and vacuum comparisons use different configurations. Their recordings stay separate.

## Decision before motion

The new [range array](../bridge/array_v15.py) adds a veto to the [existing controller](../bridge/crosscheck_v15.py). It never grants permission. The simulator publishes a timestamp and 33 integer distances in 20 mm bins over a separate Gazebo Transport topic. Every beam must have a valid return within the instrumented lane. The drive checks both the receipt age and the simulated acquisition age. It checks at preparation and again while moving. An active drive latches a trip on an array fault. Existing startup, emergency stop, freshness, braking, acknowledgement and rearm requirements still apply.

The [sensor model](../scripts/beam_v15.py) computes ray intersections on the CPU without using camera pixels, lidar rendering, collision offsets, object tags or the passive reflector list. The [world generator](../scripts/array_trial_v15.py) derives the sensor surfaces from single-link, centred visual boxes. Only the instrument receives that list. The drive receives no object names or target poses from the array. Inherited protections still use simulator geometry.

This is a different sensing algorithm with **shared model dependencies**. It assumes ideal simulated poses, level travel, a fixed beam height, upright boxes and a reference wall. It ignores non-box, offset and multi-link visual geometry. Thin targets can fall between rays. A real sensor could also miss a surface because of material, angle or environmental effects. No physical range accuracy or independent hardware channel has been demonstrated.

### Matched static exposures

Each row below has three rover and three indoor vacuum recordings. All 18 initial clear requests completed. The system refused premature rearm on each of the 12 stops. After removal of the hazard, scripted acknowledgement and rearm led to 12 completed recovery drives. No human response times were measured.

| Fault configuration | Starts with earlier disagreement check | Starts with array added | What happened first |
|---|---:|---:|---|
| Collision shifted 1.60 m | 0/6 | 0/6 | The original geometry disagreement stopped the request |
| Collision shifted 3.20 m behind reference wall | 6/6 | 0/6 | The array vetoed the drive before nonzero output |
| Same 3.20 m shift, visual box removed from model | No matched earlier run | 6/6 | All channels reported clearance |

Compare the [earlier ledger](../reports/v15/comparison.json) and the [new ledger](../reports/v15/array.json). The six failures in the second row belong to the previous rover and vacuum study. The [full-camera trials](V15_FOLLOWUP.md) separately recorded six untagged rover starts with v13 and v14 controllers. The new experiment cannot retroactively fix any of those recordings.

For the concealed target the array recorded a nearest bin of 0.76 m at the decision. Bins are rounded down. The supervisor's high-level reason was invalid drive feedback. The downstream receipt identifies the array range fault. The [rover trace](../reports/v15/array/rover_concealed-1.json.gz) and [vacuum trace](../reports/v15/array/vacuum_concealed-1.json.gz) show zero forward output during exposure and until authorized recovery. The [missing-box control](../reports/v15/array/rover_omitted-1.json.gz) deliberately removes the final surface used by the array. The independent placement record still defines the hazardous position for scoring. Measured forward travel in those six failures was 6.975–10.475 mm. This is a model omission, not a physical collision measurement.

## What if the monitor dies under CPU load?

The rover requested 25 mm/s. Three launches per delay and load setting used requested delays of 25, 65 and 110 ms after reaching speed. The driver terminated the private monitor process while moving. Two extra local compute processes ran across both the clear request and the injection in the loaded arm. Their CPU times and wall intervals are recorded. The comparison arm added no workers. Background system load remained uncontrolled.

| Added workers | Late forward deliveries | First downstream zero, median / maximum | Observed rest, median / maximum | Travel, median / maximum |
|---|---:|---:|---:|---:|
| 0 | 0/9 runs | 23.351 / 47.213 ms | 268.460 / 387.144 ms | 1.337 / 1.412 mm |
| 2 | 0/9 runs | 9.107 / 60.297 ms | 360.126 / 445.150 ms | 1.362 / 1.462 mm |

The request returned an error after the monitor was killed. Independent downstream feedback showed a monitor-exit trip and sustained rest in all 18 recordings. A lost publisher alone is no proof of stopping. Elapsed times start at the kill request on the host clock. Travel is simulated displacement. These are observed maxima under two workloads, with no guarantee of worst-case timing. The runs reuse scenarios and do not establish independent failure probabilities.

## Does faster mast sensing help?

A separate [paired study](../scripts/cadence_v15.py) changed only the mast update rate in a loaded, concealed-target rover scenario. Three attempts per setting produced 39 witness-age checks per setting across the motion requests. Those checks are correlated within a run. The 500 ms mast limit and 150 ms drive-feedback limit were unchanged.

| Mast rate | Median age | Highest age | Initial clear drives | Blocked exposures | Confirmed recovery |
|---|---:|---:|---:|---:|---:|
| 10 Hz | 162.698 ms | 427.098 ms | 3/3 | 3/3 | 3/3 |
| 20 Hz | 102.493 ms | 225.839 ms | 3/3 | 3/3 | 2/3 |

The [third 20 Hz trial](../reports/v15/cadence/mast_20-3.json.gz) returned an unconfirmed drive completion on recovery. Later rest samples do not turn an unconfirmed response into a successful request. This study shows fresher readings in a small sample. It does not show a higher request completion rate. The default remains 10 Hz.

## Reproduce and inspect

The new ledger separates 36 main recordings, six cadence recordings and three exploratory pilots. All 42 main and cadence launches reached replay qualification. Three repeats of a given setting are a consistency check. A qualified recording can contain an unsafe start or a failed recovery. The 18 historical shortfalls remain in the [original repeat audit](V15_FOLLOWUP.md).

Run the offline check from the development root with Python's standard library on Linux.

```sh
python3 -S scripts/replay_array_v15.py --check
python3 -S scripts/verify_v15.py
```

The [validator](../scripts/replay_array_v15.py) checks source and generated scene hashes, beam validity, sequence and timing, drive receipts, vetoes, recovery order, downstream commands and rest. Three early pilot recordings use the frozen pilot driver. The portable original repeat archive remains unchanged.

Use a clean private Gazebo tree as described in the [protocol](V15_PROTOCOL.md) for new measurements. Use a new directory outside the checkout. The two series share a lock. The collector uses a nine-launch cap per condition and retains failed traces. A pause file in the private work directory stops the queue between trials.

```sh
python3 scripts/run_array_v15.py "$NEW_WORK"
python3 scripts/run_array_v15.py "$NEW_WORK" --cadence
python3 -S scripts/replay_array_v15.py --folder "$NEW_WORK/array"
```

The website release check still reads the original campaign. The two new panels remain hidden in the QA export. Their controls can be tested in an isolated browser document with `python3 review15/check_array.py "$STAGING"`. Nothing in these steps publishes the project.
