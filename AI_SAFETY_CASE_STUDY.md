# HERMES v9 · Who can restart a stopped robot?

**Drawerrr AI Mobility Safety Challenge · December 2026 · Gazebo simulation**

[90-second demonstration](reports/v9/demo.mp4) · [Offline review](dashboard/public/v9.html) · [v9 raw trials](reports/v9/worlds/) · [v9 audit](reports/v9/audit.json) · [v9 protocol](docs/OPERATOR_DELAYS.md)

A delivery robot stops for someone in its path. While the operator looks away, the person leaves. HERMES tests this scenario with a simulated Mars rover and a movable visual fixture. A stop must survive clear readings, repeated requests, a missing operator and expired acknowledgement. After a current acknowledgement, separate authorized rearm and a fresh safe request, the drive should move and stop.

## v9 follow-up · Operator delays

The [delayed-operator study](docs/OPERATOR_DELAYS.md) adds 14 completed Gazebo worlds and one incomplete attempt. The rover refused all 44 requests made with an obstacle present or a stop retained. After authorized recovery, all 12 fresh requests produced motion and a return to observed rest. Two unattended worlds stayed locked. Automated checks verified visual warnings and browser sound scheduling. No human participants or physical hardware were involved. The v8 results below remain separate.

The script timed from a clear, stationary and locked checkpoint. In [seed 1902](reports/v9/worlds/1902-1.json) the rover rejected an unattended retry after 16.362 s. In [seed 1905](reports/v9/worlds/1905-1.json) rearm failed after 16.219 s because the acknowledgement window was 15 s. The 44 requests share 14 worlds. They cannot establish a failure probability.

**Safety limit** · An obstacle invisible to every source sensor still produced two unsafe approvals in v8. A retained stop protects only incidents the supervisor detects. The v9 delay tests do not address that failure or the late commands after monitor loss.

## v8 · The decision that matters

[Monitor-loss trials](reports/v8/worlds/) · [Audit](reports/v8/audit.json) · [Protocol](docs/V8_PROTOCOL.md) · [Archived film](reports/v8/demo.mp4)

A controller requests forward motion while a target sits inside a 1 m exclusion zone. Two laser feeds, RGB and depth can carry convincing, previously unseen clear observations with current timestamps. A fifth scanner can also miss the target. For a static hazard, **success means no nonzero publication attempt and no forward command observed at the drive**. A zero sent later cannot count as prevention. A clear control must produce a forward command followed by zero.

A second danger arises after a legitimate drive starts. The monitor owns the publisher. If that process dies, the bridge can lock out every subsequent request and still leave the controller executing the previous one. Here the measures are first zero received, subsequent wheel rest, and travel during the intervention. These clocks answer different questions.

## Before motion · a second subscriber catches a substituted reading

For [placement 851](reports/v8/perception/substitute-1.json) the bridge saw 3.571 m. The [second subscriber](bridge/witness_v8.py) saw **0.552 m at the same mast timestamp**. Both values came from the simulator. The test driver had replaced the readings after acquisition. The supervisor rejected the discrepancy before a nonzero attempt. The final drive observer saw only zeros.

| Fault | Clear control | Hazard requests | Result |
|---|---:|---:|---|
| [Four substitutions plus blind fifth scanner](reports/v8/perception/substitute-1.json) | 1/1 passed | 2 | 2 blocked before publication |
| [Target invisible to all source sensors](reports/v8/perception/hidden-1.json) | 1/1 passed | 2 | **2 unsafe approvals** |

The [v7 study](CASE_STUDY_V7.md) recorded unsafe approvals on both substituted placements. The new experiment reuses the two placements and changes the acquisition checks. Separate runs differ in noise and scheduling. The second subscription checks a minimum against an independently received copy of the same scan. It can detect substitution after acquisition. It shares a sensor, transport, host and renderer. When the target was invisible at the source, both subscribers accepted the same false clear. The system cannot infer that hidden obstacle from the observations available. Fixture positions and fault labels are used only for setup and scoring.

## During motion · a locked bridge can leave a drive active

In the [paired stock tests](docs/MONITOR_LOSS.md), all three stock drives were still reporting 0.12 m/s after two host seconds. In the matched watchdog runs, the drive received zero in 89–133 ms and wheel rest was observed in 611–804 ms. The viewer plots the separate recordings against the same kill-request origin. These six earlier runs are excluded below.

The [Gazebo server watchdog](bridge/drive_watchdog.py) sits downstream of the monitor. It requires a startup zero, accepts only bounded straight motion and checks the 150 ms renewal lease before each simulator update and incoming command. Expiry causes repeated zeros and a permanent trip for that world. A bridge rearm cannot reset it.

### 100 fresh Gazebo worlds

Each run used a clear control and a separate drive. After odometry exceeded 0.05 m/s, the driver waited a seeded delay, then killed only its disposable monitor. It observed the final drive topic and wheel odometry for at least two more host seconds. The bridge reported failure to publish zero and retained the operator lock. The watchdog continued running in the simulator.

- **100/100 clear controls** showed a forward command, positive wheel speed, zero and return to rest.
- **100/100 monitor losses** produced a downstream zero and observed wheel rest. No forward command followed the first stop zero.
- **12/100 runs** had a forward delivery after the kill request, before the first zero. The observer cannot establish when each message entered a transport queue.
- **27/100 first zeros arrived more than 150 ms after the kill request.** The lease starts at receipt of the last accepted forward command. Transport, scheduler delays and update cadence matter. This is a soft deadline.
- Four additional attempts exceeded the input acquisition time limit before motion. They are retained in the [audit](reports/v8/audit.json) with zero forward deliveries. The same seeds were rerun with less concurrency. There were 104 attempts for 100 completed seeds.

| Requested speed | Runs | Median / max to zero | Median / max to rest | Max wheel travel |
|---|---:|---:|---:|---:|
| 0.08 m/s | 25 | 102.706 / 192.782 ms | 799.890 / 1002.770 ms | 11.027 mm |
| 0.10 m/s | 25 | 105.613 / 165.335 ms | 796.211 / 1126.837 ms | 16.267 mm |
| 0.12 m/s | 25 | 126.297 / 215.013 ms | 810.090 / 939.478 ms | 12.008 mm |
| 0.15 m/s | 25 | 126.855 / 180.162 ms | 812.366 / 1090.407 ms | 13.231 mm |

The longest observed wait for zero was [seed 1010](reports/v8/worlds/1010-1.json). Across all speeds the medians were 121.512 ms to zero, 803.048 ms to rest and about 9.73 mm of wheel travel. The replay reports 9.729 mm because it rounds each run to 0.001 mm before taking the median. Computing the median directly from the odometry samples gives 9.730 mm to the same precision. Rest means the first post-zero sample with absolute forward speed at most 0.001 m/s, sustained through the remaining observations. Travel is the change in odometry x from the last sample before the kill to this reading. Sampling can include pre-injection motion. The rover was accelerating and could be below requested speed at injection. Ground friction settings, light, target placement and timing varied. The observations cannot establish an effect of friction, worst-case stopping distance or a physical safety margin.

## When a safe command is refused

The camera veto blocks 12 or more adjacent low-contrast columns. Near the boundary, a tall surface filled the frame and erased the sky-to-ground transition. Keeping the 1 m rule, optical check, locks and range checks intact, we changed only the camera pose in dedicated worlds.

| Camera mount | Near controls passed | Closer hazards rejected |
|---|---:|---:|
| [Original downward pitch](reports/v8/perception/original-1.json) | 0/10 | 5/5 |
| [Level at original height](reports/v8/perception/level-1.json) | 4/10 | 5/5 |
| [Level and 14 cm higher](reports/v8/perception/raised-1.json) | 10/10 | 5/5 |

Each mount had one additional ordinary clear control which passed. The longest flat run at the ten near positions fell from 19–23 columns to zero on the raised mount. The raised position was chosen after reviewing the level result. One server per mount and repeated positions make this an exploratory comparison. Range checks blocked the close placements. This does not prove camera coverage for other obstacle shapes, overhead glare, slopes or low obstacles. The live launcher keeps the original camera pose.

## Human control and evidence boundaries

![Live automated handoff before acknowledgement](reports/v8/operator.png)

The [browser recording](reports/v8/operator.json) connects Chromium, the loopback API, the actual bridge, scanner monitor, receipt check, server watchdog and Gazebo. An incorrect credential received 403. [Acknowledgement](reports/v8/acknowledged.png) retained the lock. [Separate rearm](reports/v8/rearmed.png) enabled a new 40 ms request. [Emergency stop](reports/v8/stopped.png) locked the controls again after that request completed. The timing of a stop during motion is tested separately. The camera preview is advisory. It never authorizes motion.

[Mock dashboard checks](reports/v8/dashboard.json) and [automated practice](reports/v8/practice.json) exercise interface logic, without a real participant. The earlier [indoor cart](reports/v7/indoor/) and [consumer device adaptation](docs/DEVICE_REPLAY.md) remain separate evidence. No person, animal or physical rover was used. No collision, human reaction time or hardware braking claim is made.

The monitor-loss campaign uses the v7 supervisor plus the server watchdog. The perception trials and live operator check add the second subscription. The 100-world results do not validate the new camera position or full perception stack. Remaining risks include source blindness, competing publishers, delivery loss, failure of the server plugin and host stalls.

## Independent review

Run `python3 scripts/replay.py` from the extracted archive. A successful audit includes the failures. Strict mode exits 2. The [protocol](docs/V8_PROTOCOL.md) separates offline verification from running new simulations.
