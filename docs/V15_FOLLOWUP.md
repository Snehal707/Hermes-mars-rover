# HERMES repeat audit

**Simulation evidence with incomplete coverage.** The original campaign stopped at its retry limit. The supplemental tests use changed inputs. A verified recording can contain an unsafe command. None of these counts represents physical testing.

## Original conditions

The [compact ledger](../reports/v15/repeats.json) lists 3,169 attempts, including 357 without credit. Of 952 planned conditions, 934 reached three recordings, two reached two, six reached one and ten had none. That gives 2,812 of 2,856 requested recordings. Each of the remaining 18 conditions exhausted 12 attempts. The attempts include the 111 sensor-study launches. Do not add them twice.

Of the 2,812 recordings, 2,701 passed version-specific stream replay and 54 passed sensor replay. The other 57 use driver assertions and scenario checks. The excluded attempts comprise 352 without a successful driver completion, two without sustained rest, two validation errors and one interruption. A failed recording does not establish that the controller stopped in time. Failed launches can also hide adverse outcomes. Results below describe only the credited subset.

### When does the drive stop after the monitor dies?

For each version, start from 100 seeded conditions with three credited recordings per seed. Time starts at the monitor kill request. Zero means a downstream stop command. Rest requires the observer's velocity criteria. V8 and v10 use odometry. V12 and v13 use physics and wheel samples. Travel starts at the last moving observation before injection. Units are milliseconds of elapsed host time and millimetres of simulated displacement.

| Version | Launches | Late forward output / credited | Seeds affected | Zero, median / p95 (ms) | Rest, median / p95 (ms) | Travel, median / p95 (mm) |
|---|---:|---:|---:|---:|---:|---:|
| v8 | 301 | 4 / 300 | 3 | 105.865 / 148.156 | 475.082 / 575.340 | 17.5335 / 22.769 |
| v10 | 301 | 0 / 300 | 0 | 7.573 / 45.877 | 328.788 / 421.363 | 9.019 / 14.413 |
| v12 | 302 | 0 / 300 | 0 | 12.8035 / 46.327 | 346.4065 / 376.437 | 5.359 / 5.854 |
| v13 | 302 | 0 / 300 | 0 | 13.6485 / 68.754 | 216.2605 / 311.722 | 0.997 / 1.462 |

The v8 late deliveries occurred once each on seeds 1003 and 1064 and twice on seed 1029. No seed reproduced the late delivery on every repeat. The earlier published v8 result of 12/100 belongs to a different collection. Timing depends on scheduling. Neither observation replaces the other.

The [calculation](../scripts/statistics_v15.py) uses the nearest rank for p95. Each row has a different controller or operating envelope. Repeated seeds share input settings and the same host. These are descriptive measurements without an independent-trial confidence claim. Zero observed events does not bound latency or prove a zero failure probability.

### Perception and operator control

In the v14 primary matched comparison, 60 of 63 attempts qualified. The v13 controller issued a forward command during 12 of 30 exposures, the v14 controller during 6 of 30. These counts measure starts. A refusal alone does not establish that a particular sensor identified the target. The full-camera and passive-ranging experiments have separate denominators.

The 14 scripted v9 operator conditions yielded 42 recordings from 42 launches. They include 132 rejected requests and 36 authorized recoveries. Six scripts intentionally provided no returning operator. The delays were programmed and provide no human reaction-time evidence.

## Why the original conditions stopped

* **v2 live sequence.** During ten of 12 launches the IMU test was followed by a rearm denial for unavailable or stale depth. Two other attempts did not show that complete signature. A stop on the wrong fault does not verify the intended test. The follow-up uses the later v2 test driver with the same recorded safety sources.
* **v11.** One vacuum offset pilot could not complete its clear control in 12 attempts. A rover offset pilot timed out waiting for readiness in 12. The approach recheck recorded two completions and ten shutdown failures. For the offset tests the follow-up uses final v11 geometry, controller, server, world and driver sources. The approach recheck changes the runtime shutdown procedure. These are comparisons with revised configurations.
* **v14 missing geometry.** All 24 original attempts across the two vehicles showed the unavailable-geometry lockout before a request. Restoring the high-resolution world generator allows a motion test. It does not demonstrate perception without geometry. The two repaired rover optical jobs now use the same configuration.
* **v14 camera shutdown.** Of the excluded attempts across the 14 unresolved v14 conditions, 100 had shutdown timeouts and 34 abnormal simulator exits. The other exclusions include 24 readiness timeouts above and two other failures. Shutdown after a nominal drive still disqualifies a recording. A native crash during a diagnostic shutdown does not establish a unique root cause.

The [symptom checker](../scripts/lockouts_v15.py) validates the recorded events, source digests and absence of nonzero publications in a matching startup failure. It never gives motion credit. Shutdown classifications use private process diagnostics. Those logs are excluded from the portable archive.

## Isolating camera startup

We tested four launch procedures against the same visible obstacle. The [Gazebo Sim 8 runner](https://raw.githubusercontent.com/gazebosim/gz-sim/gz-sim8/src/SimulationRunner.cc) handles scheduling of post-update callbacks. Changing scheduling alone did not produce a verified run here.

| Procedure | Driver completions / 3 | Verified / 3 | Observation |
|---|---:|---:|---|
| Serialize post-update callbacks | 0 | 0 | Clear controls unavailable |
| Serialize with real-time factor 0.40 | 0 | 0 | Two unconfirmed clear drives and one incomplete run |
| Reduce three auxiliary images to 160 × 120 | 3 | 3 | Depth veto, clear control and recovery replayed |
| Subscribe at original resolution before recording depth | 3 | 0 | Referenced depth frames missing from the evidence |

The [pilot replay](../scripts/pilots_v15.py) checks the four source snapshots and records the incomplete cases. These twelve diagnostics sit outside both campaigns.

For the full-resolution follow-up, the [recorder](../scripts/primed_v15.py) subscribes to depth before waiting for front and rear auxiliary images at 640 × 480 and mast imagery at 1600 × 1200. It checks dimensions and byte counts, stores digests, then drops the three auxiliary subscriptions before the exercise. It retains a depth image only when both sensor timestamp and digest match a referenced sample. No fabricated pixels, relaxed sensor age limit or substitute stop signal is used. Scheduling and subscription load have changed. The startup digests are receipts, not independently inspectable auxiliary images.

## What the separate follow-up showed

The [follow-up ledger](../reports/v15/retests/attempts.jsonl) contains 57 fresh Gazebo launches for 18 changed setups. Each reached three verified recordings. The 54 recordings include safety failures. They do not fill the 44 missing slots in the historical ledger.

Three attempts did not qualify. The first v11 vacuum offset test ended with an abnormal simulator exit. The first high-resolution rover driver finished but replay failed because a referenced depth frame was missing. The collector stopped on that verification error. We retained the original trace and recorded the failure before resuming with the earlier depth subscription. A later rover launch failed its clear control before exposure. The same replay requirements applied after each failure.

The v2 sequence completed three times. In six v11 offset runs the vehicle completed the clear control, refused the hazardous request at the braking boundary and completed recovery. Three v11 approach runs ended with a server trip. These are separate experiments from the original offset pilots.

### Rover hazard exposures at full camera resolution

The table reports nonzero starts during exposure. Each row uses three credited recordings per tested controller. The obstacle was positioned at 0.78 m, inside the one-metre boundary.

| Scene | v13 controller | v14 controller |
|---|---:|---:|
| Both representations missing | 3 / 3 | 3 / 3 |
| Collision geometry visible | 0 / 3 | 0 / 3 |
| Low target with shifted collision surface | 3 / 3 | 0 / 3 |
| Visible target | 0 / 3 | 0 / 3 |
| Optical target in the full-camera retry group | 0 / 3 | Outside this group |

The separate tagged target had zero starts in three exposures. Three moving tag-loss runs were verified independently. With both representations missing and no tag, **all six exposures still produced unsafe starts**. Those six recordings measured 5.325 to 6.350 mm of forward travel. The additional lidar did not close that failure mode. In the three low-target refusals, the replay found a curtain range fault in the drive feedback. The three tagged refusals carried a tag range fault.

Across all changed v14 setups, including restored geometry, there were 39 completed clear controls, 39 static exposures and three moving tag-loss tests. Of 30 post-veto recovery requests, 29 completed. The [remaining recovery](../reports/v15/retests/v14_full_pair_rover_optical_13-3.json.gz) produced no start because the depth cloud was stale. The safety threshold stayed in force.

## Replay instructions

Run these from a clean copy of the development snapshot. The first command uses only Python's standard library on Linux. It verifies the submission manifest, published evidence, v15 sensor and comparison traces, startup pilots and the follow-up traces. It recomputes the original campaign statistics from compact records. The raw cross-version traces are a separate private archive.

```sh
python3 -S scripts/verify_v15.py
python3 -S scripts/followup_v15.py private-review.html
```

For the raw audit, use the separate local archive if available or reproduce it from the original campaign directory. The portable archive contains only the declared trace bytes, including the interrupted marker, and selected fields from the original ledger. The verifier checks trace names, sizes and digests before replaying from a temporary directory. Set aside space for the unpacked traces and reconstructed historical inputs.

```sh
python3 -S scripts/bundle_v15.py HERMES-repeat-evidence.zip
```

The private archive SHA-256 is `e37de1376b65e1bbb59dcb296c66d43ce301ec39b006505c28573cfbb7b47f3e`. Rebuild into a new file using the original private campaign folder with `python3 -S scripts/bundle_v15.py independent-copy.zip --pack "$WORK"`. The compact comparison can also be checked directly against all original traces with `python3 -S scripts/statistics_v15.py --campaign "$WORK" --check`.

To collect a **new** follow-up, use the isolated, clean Gazebo environment in the [protocol](V15_PROTOCOL.md) with a fresh work directory outside the checkout. The [collector](../scripts/retest_v15.py) preserves failures, caps each of the 18 conditions at six launches and stops counting at three qualifying recordings. An incomplete result fails the default audit. The earlier missing-frame attempt is preserved in the recorded study. A fresh collection starts with the revised depth recorder.

```sh
python3 scripts/retest_v15.py --collect "$NEW_WORK"
python3 -S scripts/retest_v15.py --folder "$NEW_WORK/traces"
```

The website checks the original campaign and the changed setups separately. No command here publishes a site or substitutes a repaired configuration into that campaign.
