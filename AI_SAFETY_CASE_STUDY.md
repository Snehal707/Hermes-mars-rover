# HERMES v12 · Can a Mars rover keep a metre clear?

**Drawerrr AI Mobility Safety Challenge · Local review candidate · Gazebo simulation**

[Watch the 90-second demo](reports/v12/demo.mp4) · [Open the interactive replay](reports/v12/review.html) · [Read the protocol](docs/V12_PROTOCOL.md) · [Inspect the audit](reports/v12/audit.json)

A six-wheel Mars rover is moving when the simulator places an obstacle about 20 mm beyond its one-metre safety boundary. In the earlier trial, the rover crossed the boundary by **22.5 mm**. In the new trial, it stopped with **17.6 mm to spare**.

The rover now limits speed before an obstacle appears. A wide depth camera checks the shape of the path. The controller still requires every existing safeguard to agree before starting, and checks the wheels and chassis before reporting a completed move.

| Minimum clearance after a requested 1.020 m insertion | V11 at 0.150 m/s | V12 at 0.025 m/s |
|---|---:|---:|
| Mars rover | 0.977452 m | **1.017620 m** |
| Indoor vacuum, separate transfer test | 0.976455 m | **1.017370 m** |

These are individual runs. V12 travelled at one-sixth the speed and used a different obstacle placement mechanism. The experiment cannot isolate the effect of the camera. The vacuum tests the same safety logic on a smaller simulated robot under Earth gravity.

## Where the protection worked and where it fell short

Some of the [50 primary recordings](reports/v12/terrain/) include multiple requests. Two additional attempts ended early.

- **14 of 14 prohibited requests were denied before motion.** Nine involved obstacles, three exceeded the speed reserve and two involved unsupported directions. Six startup locks are separate.
- **22 of 28 clear or recovered requests completed.** Four recoveries ended without confirmation. The rover also refused a clear path beside a rock and the vacuum refused a pass beside a fixture.
- **15 of 17 sudden forward insertions kept at least 1 m clear.** In the other two, the first sample was already inside the boundary. A separate lateral crossing reached 0.929024 m.
- **Invisible objects remain a weakness.** The depth camera flagged all seven visible offset and edge hazards and missed both hidden ones. Gazebo collision geometry triggered both refusals. A physical robot cannot assume that access.

The [separate v11 monitor-loss study](reports/v12/loss/) recorded 0 trials with a late forward delivery across 100 completed monitor terminations. All 100 reached observed rest. The study retains 19 incomplete attempts. These runs exercised the earlier interlock at higher speeds.

## Verify the evidence

Extract the submission and open [review.html](reports/v12/review.html) in a browser. Choose the rover and 1.020 m, then select 1.000 m to see the failure. To check the recordings and regenerate the decisions offline, run the following from the project root with Python 3.12.

```bash
python3 scripts/package_submission.py
python3 scripts/replay.py
```

Replay verifies the recorded failures too. Strict mode returns status 2 because those failures remain. The [nine diagnostic repeats](reports/v12/isolated/) are reported separately. This experimental profile supports straight forward motion in generated worlds. No physical braking, real-device performance or human reaction time has been validated. The [published v10 site](https://snehal707.github.io/Hermes-mars-rover/) covers an earlier release.

## What authorizes motion?

The mission software can request a drive. The supervisor checks the operator lock, sensor freshness and clearance, and the simulator checks whether the requested speed leaves braking room. A decision applies to one request. Acknowledgement records that the incident was seen. A separate authorized rearm and a fresh drive are required to move again.

The additional [depth decoder](bridge/perception_v12.py) estimates clearance from pixels without consulting model origins. In the [offset rover trial](reports/v12/terrain/rover_offset-1.json.gz), the camera estimated 0.755 m after allowances. The obstacle surface was 0.780 m away despite a two-metre model offset. In the [invisible trial](reports/v12/terrain/rover_invisible-1.json.gz) it returned no obstacle. The simulator veto remains essential.

The [speed calculation](bridge/adaptive_v12.py) assumes a hazard will become observable by 1.020 m. It reserves 10 mm for uncertainty and budgets reaction and braking distance. That limits a clear approach to 0.031 m/s and a degraded approach to 0.020 m/s. The [partial-view trial](reports/v12/terrain/rover_partial-1.json.gz) rejected 0.025 m/s, held the lock through acknowledgement and completed a new 0.015 m/s drive after rearm. An automated driver performed these steps.

## How do we know the rover stopped?

A separate observer records commands at the drive input. Physics samples provide the movement and rest checks. In the [rover monitor crash](reports/v12/terrain/rover_monitor-1.json.gz), the bridge could no longer publish zero. The downstream interlock issued zero 6.736 ms after the kill request. Measured rest followed at 378.545 ms from that same request. This is one v12 observation. The separate v11 campaign uses a different speed policy.

The [terrain protocol](docs/V12_PROTOCOL.md) covers slopes, friction inputs, timing, controls and inconclusive tests. The simulated rover cannot establish real traction, perception under dust or protection against sources that all report false clearance. The one-metre requirement failed when the obstacle appeared too late. The system cannot promise that warning distance in an uncontrolled environment.

## Archived v11 study · Can a Mars rover prove it stopped?

**Drawerrr AI Mobility Safety Challenge · Local Gazebo study · Simulation only**

[Open the offline study](reports/v11/review.html) · [Inspect the measurements](reports/v11/audit.json) · [Reproduce v11](docs/V11_PROTOCOL.md) · [Published v10 viewer](https://snehal707.github.io/Hermes-mars-rover/)

A Mars rover requests a forward drive. Its sensors report a clear path, but an obstacle sits inside its path. Can the rover refuse before the first command? Once a drive starts, can it measure the remaining distance and verify that the chassis actually stopped?

The new simulation profile checks collision geometry as well as sensor reports. It requires request-matched evidence of wheel and chassis motion, a zero command and sustained rest before reporting completion. The six-wheel rover is the primary experiment. A separate indoor vacuum tests whether the same gate transfers to a smaller platform.

| V11 measurement | Mars rover | Indoor vacuum |
|---|---:|---:|
| Static hazards denied before motion, including two displaced origins each | 6/6 | 6/6 |
| Safe controls with confirmed motion and rest | 14/14 | 13/14 |
| Known fixed obstacles with at least 1 m retained | 7/7 | 7/7 |
| Closest gap after sudden insertion at 1.02 m | **0.977452 m** | **0.976455 m** |

**Both sudden insertions breached the one-metre margin.** At the same known starting distance both profiles refused the faster command, allowed a fresh slower request after recovery and stopped outside the boundary. One vacuum recovery tripped early. The [protocol](docs/V11_PROTOCOL.md) separates earlier interlock stops, native shutdown faults, 13 development attempts and nine repeat attempts from the 52 primary and fixed recordings.

## What changed since v10?

In [v10](reports/v10/perception/offset-852-1.json) moving a model's origin while leaving its surface in place bypassed the ideal occupancy sensor. The new profile adds actual collision boxes to the previously visual fixture. It checks each box against the robot's full forward corridor and fails closed for an unmodeled visual link. This uses privileged scene geometry. It does not solve arbitrary deception of every source, missing world objects or physical perception.

The [rover trial](reports/v11/worlds/rover-offset-852-1.json) used the old placement and refused a new drive and rearm until the obstacle cleared. A [separate frontal test](reports/v11/worlds/rover-front-1.json) avoided overlap with the conservative chassis envelope. The [disconnected drive](reports/v11/worlds/rover-drive_unplugged-1.json) received a forward command on the topic but produced no wheel or chassis motion. The supervisor locked without claiming completion.

For a [known obstacle at 1.02 m](reports/v11/fixed/rover-reserve-1.json), a 0.15 m/s drive required 1.0925 m and was refused. After authorized recovery, a 0.03 m/s drive required 1.0193 m and the rover stopped at 1.017813 m. In the [sudden case](reports/v11/worlds/rover-intrusion-1.json), the faster drive was already underway before the obstacle appeared. The threshold cannot recover missing braking distance. An earlier warning or conservative operating speed would be necessary for that exposure.

The v11 tests use generated worlds and a dedicated experimental bridge. Earlier web, dashboard, monitor-loss and operator evidence below describes the original releases. No physical braking or human response time was measured.

## Archived v10 study · Monitor loss and visibility

**Drawerrr AI Mobility Safety Challenge · December 2026 · Simulation only**

**[Interactive v10 study](https://snehal707.github.io/Hermes-mars-rover/)** · [Watch 90 seconds](https://snehal707.github.io/Hermes-mars-rover/demo-v10.mp4) · [Download the review ZIP](https://github.com/Snehal707/Hermes-mars-rover/releases/download/drawerrr-v10.0/HERMES-Drawerrr-v10.zip)

[Compare matched runs](reports/v10/review.html) · [Crash records](reports/v10/worlds/) · [Visibility records](reports/v10/perception/) · [Audit](reports/v10/audit.json) · [Reproduce the experiment](docs/V10_PROTOCOL.md)

## Scenario and safety boundary

Consider a delivery robot approaching someone in a corridor. The controller requests forward motion despite an apparent clear path that may be wrong. The second hazard is losing the process responsible for renewing permission while already moving. HERMES uses a simulated Mars rover and a movable visual fixture to test both hazards. The isolated v10 profile permits straight forward motion up to 0.15 m/s.

**Before motion**, a target inside the 1 m boundary must prevent even the first positive authorization. A start is already a failure, regardless of how little the robot moves. Clear controls must still receive a forward command and a stop. A current acknowledgement cannot override occupancy or a missing channel.

**During motion**, the goal is zero additional forward deliveries after the monitor kill request, an observed zero and sustained wheel rest. There is no certified maximum latency. The observer measures deliveries on the drive input topic. Wheel odometry supplies separate evidence of motion. All times use the host clock.

## What changed after monitor failure?

The old watchdog forwarded each renewal. The [new server interlock](bridge/interlock_v10.py) publishes one start per movement. A valid renewal refreshes the 150 ms lease internally. The server also checks a Linux process descriptor on each update and command. On exit or expiry it trips permanently for this world and repeats zero commands. The bridge remains latched when its own attempts to send zero through the dead worker fail.

| Outcome for the same 100 seed settings | v8 | v10 |
|---|---:|---:|
| Trials with a late forward delivery | 12 | 0 |
| First zero, median / maximum | 121.512 / 215.013 ms | 13.154 / 34.649 ms |
| Observed rest, median / maximum | 803.048 / 1126.837 ms | 629.760 / 837.067 ms |
| Wheel travel, median / maximum | 9.729 / 16.267 mm | 5.693 / 9.874 mm |

Every completed pair included a successful nominal motion and return to rest, then a verified monitor death while moving. The upstream observer recorded 732 positive renewals across those controls and fault requests. The drive observer saw a single start per movement. No forward followed the first stop zero. The slowest [first zero](reports/v10/worlds/1014-1.json) and [wheel rest](reports/v10/worlds/1057-1.json) are directly inspectable.

Across matched seeds, the first zero arrived sooner in 100/100, rest took longer in 8/100 and travel increased in 5/100. In [seed 1063](reports/v10/worlds/1063-1.json), rest took 820.586 ms compared with [657.753 ms in v8](reports/v8/worlds/1063-1.json). Matched settings cannot remove host load, simulation rate or sampling effects. Wheel travel starts at the last pre-kill odometry sample. Timing is conditional on a successful injection.

**One missing receipt.** In [1094](reports/v10/worlds/1094-1.json) the bridge recorded a successful final renewal 2.8 ms before the kill request. The upstream observer did not record it. We cannot establish whether that renewal reached the server. The separate downstream evidence includes one start for this movement, the first stop zero and subsequent zeros. This run stays in the timing analysis. Replay flags the gap and excludes that renewal from the observed count.

**Availability matters.** There were 114 v10 attempts for 100 completed injections. 86 seeds completed on their first attempt. All 14 incomplete attempts ended before injection. In 3 the drive observer saw no positive command, in 5 it saw one start, and in 6 it saw two. In [1020, attempt 1](reports/v10/worlds/1020-1.json), the bridge reported completion for a second request although no second start reached the observer. The bridge lacks acknowledgement from the server interlock. These records cannot identify the internal cause of every suppressed start. They stay in the [audit](reports/v10/audit.json) alongside all retries. A separate setup pilot is excluded.

## Can the rover see an obstacle the rendered sensors miss?

The new logical camera uses simulated model presence. A valid detection vetoes forward motion even when the mast witness, proximity scan and earlier bridge checks agree on clear. It receives no scenario labels or ground-truth target coordinates from the driver. It does depend on privileged simulator information.

| Gazebo test, seeds 851 and 852 | Observation |
|---|---|
| [Original hidden placement](reports/v10/perception/hidden-851-1.json) | Both blocked before any positive publication. Both rearm attempts with the hazard present failed. After clearing the scene and obtaining fresh authorization both new requests passed. |
| [Missing occupancy](reports/v10/perception/disconnected-852-1.json) | Both authorized rearm attempts failed. Both subsequent requests stayed locked. |
| [Obstacle introduced in motion](reports/v10/perception/intrusion-851-1.json) | First downstream zeros at 161.639 and 162.410 ms from requesting placement. Rest at 707.544 and 730.622 ms. Each monitor issued one further renewal. Neither reached the drive as a forward command. |
| [Displaced reference point](reports/v10/perception/offset-851-1.json) | Both unsafe requests were approved. The observer saw only zeros in 851 and [a positive command in 852](reports/v10/perception/offset-852-1.json). Both count as decision failures. |
| Clear and recovered controls | All eight short commands reached the drive and were followed by zeros. |

The visual surface stayed in place in the offset test. Its model origin moved 2 m farther forward. The sensor missed it, so all available evidence again suggested a clear path. A practical system needs independent coverage of the actual swept space and feedback from the drive. This study cannot show that a new sensing channel always covers a real person, prove physical braking, or establish a failure probability.

Run `python3 scripts/replay.py` for offline verification. The evidence below preserves the historical v9 operator study and earlier results. Scripted operators, browser automation, unit tests and live Gazebo runs answer different questions.

## v9 archive · Who can restart a stopped robot?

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
