# HERMES v11 · Physics feedback and stopping distance

The primary experiment uses the six-wheel Mars rover. A second simulation tests the same gate on a household vacuum. Both are straight-line, level-ground Gazebo experiments. No physical device, participant, autonomous user study or real-world braking measurement is involved.

[Offline comparison](../reports/v11/review.html) · [Campaign data](../reports/v11/worlds/) · [Fixed targets](../reports/v11/fixed/) · [Results](../reports/v11/audit.json) · [Development attempts](../reports/v11/pilots/)

## What is being tested?

A controller requests motion despite an apparently clear path. The v10 simulated logical camera can miss a nearby surface when the model origin lies farther away. In v11 the [server](../bridge/server_v11.py) walks the other models and their links, computes [Gazebo link collision boxes](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1Link.html) and transforms all eight corners into the robot's forward and lateral frame. The nearest overlapping box determines the gap. No fixture names, seeds or expected outcomes enter the safety code.

The [geometry veto](../bridge/geometry_v11.py) uses height above the level world floor. It excludes the floor, objects fully behind the robot and objects entirely outside the straight swept corridor. Contact at the lateral boundary counts as overlap. Each box conservatively encloses all the link's collision shapes. Invalid bounds, failed geometry reads or a visual link lacking collision geometry inhibit motion. The extra veto uses privileged simulation data. An object omitted entirely, or inadequately represented by an otherwise valid collision shape, may evade it. An independent physical ranging system would need separate validation. A second subscriber cannot establish the truth of its own source.

## Robot configurations

| Property | Mars rover | Indoor transfer test |
|---|---|---|
| Drive | Six wheel joints, radius 0.27 m | Two drive wheels of radius 0.032 m and two support skids |
| Gravity | 3.721 m/s² | 9.81 m/s² |
| Conservative forward reach | 2.40 m | 0.17725 m |
| Corridor half-width | 1.40 m | 0.20 m |
| Height test above floor | 2.80 m | 0.12 m |
| Scene | Original terrain objects, finite level floor | Room, walls, cabinet and furniture leg |

The [generator](../scripts/world_v11.py) modifies disposable files only. It rotates the rover running gear and chassis so that positive drive moves along the forward sensor axis. The depth camera moves to the front, away from the rotated shell. The original 1 m minimum remains. The vacuum uses the diameter and overall height listed for the [iRobot Roomba 675 series](https://support.irobot.ca/articles/en_US/Knowledge/163), 35.45 cm and 9.98 cm. Its modeled mass, sensors, camera field of view, drive configuration and braking assumptions are experimental. No commercial firmware, real sensor suite or manufacturer performance claim is involved. Legacy topic and frame identifiers are retained so the same input validators run on both robots.

The two displaced trials per robot use the v10 generator's seeded coordinates, with the origin displaced 2 m and the link shifted back. Some old placements overlap the rover's new conservative hull. These are veto tests only. The rover fixture has contact response disabled to prevent an artificial collision impulse. Additional front and edge placements are measured beyond the hull. A 45 cm wide obstacle overlaps the corridor by 25 mm at the edge. Moving its centre to 30 cm beyond the half-width leaves 75 mm clear. A visible control exercises the ordinary range veto. The visual-only case deliberately removes collision geometry.

## What counts as completion?

1. Require fresh sensors, operator acknowledgement and separate authorized rearm. Retain the v10 occupancy check, independent mast receipt, monitored drive lease and process-exit check.
2. The bridge creates a fresh request identifier for the simulator. The server accepts preparation from rest for a limited time. A valid preparation by itself sends no motion. The velocity path still passes through the previous gates.
3. The server records the start and checks for forward chassis displacement and every wheel turning. The bridge checks for missing startup evidence after 300 ms during the drive. Absence of feedback for more than 150 ms is a fault. A stale, mismatched, malformed or expired completion cannot confirm the request.
4. A completed duration leaves the request pending. The [bridge](../bridge/confirmed_v11.py) requires a matching measured start, motion, zero and at least four consecutive stationary samples. The position-derived speeds, vertical movement and individual wheel speeds must be within 0.001 m/s. The final wait is bounded to three host seconds. Failed confirmation latches a stop.
5. Replay checks a second subscription to the same physics stream as well as monitor and drive topics. The second subscription is an observer of the same server, not independent hardware. A drive-topic delivery alone can occur even with DiffDrive disconnected.

The server estimates velocity from changes in position because Gazebo can retain a small reported velocity after sleep. Published linear velocity is retained for comparison. The startup guard checks vertical settling before movement. A local Linux process descriptor and isolated transport partition are required. Tickets correlate observations on that private partition. They are not authentication against hostile local publishers. A tripped server requires a fresh simulation.

## Braking rule and measurement

For speed v in m/s and positive assumed braking magnitude a in m/s², the threshold in metres is

```text
1.00 + 0.01 + 0.25 × v + v² / (2 × a)
```

The fixed reserve is 10 mm. The 250 ms allowance is a design assumption, not a certified reaction bound. The gate uses the largest requested or measured speed and keeps the 1 m floor. The [DiffDrive](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1DiffDrive.html) minimum linear acceleration is configured to −0.25 or −0.50 m/s². A setting is not guaranteed traction. Sampling is scheduled approximately every 5 ms of **simulation time**. The recorded pose, speed and minimum observed gap determine the result. Host times for message delivery and simulation times for braking are separate.

- **38 primary worlds** include controls, blocked starts, disconnects, emergency stop, monitor death and target insertion. For approaches the fixture is commanded into position 12 mm beyond the calculated limit after acceleration. The separate late-intrusion case requests placement at 1.02 m at 0.15 m/s and 0.25 m/s² deceleration. Placement takes time. The actual first measured gap and the full minimum are preserved. A stop before a measured threshold trip gets no credit for validating the braking rule.
- **14 fixed worlds** avoid the pose service during motion. Each robot approaches six known targets at three speeds and two braking settings. The initial gap includes the threshold, acceleration distance at 0.5 m/s² and 6 mm for cruise. A seventh trial per profile requests 0.15 m/s at 1.02 m and, after a refusal and authorized recovery, separately requests 0.03 m/s. No automatic restart or speed substitution occurs.
- **Travel after the veto** is the change in chassis x from the first recorded running threshold trip to the first sustained rest receipt. The threshold itself drops as the drive slows. The minimum gap is scored against the unchanged 1 m floor. Discrete sampling cannot bound unseen intervals.
- Runs cover specific scenes and are correlated. A single measurement per condition cannot give a reliability estimate. No v10 latency statistics are carried over as v11 measurements.

## Reproduction

Python 3.12 and the standard library suffice to verify the extracted evidence.

```bash
python3 scripts/package_submission.py
python3 scripts/replay.py
python3 scripts/replay_v11.py
python3 scripts/build_v11.py --check
```

Use the local browser checks with the packages in requirements-browser.txt and Playwright Chromium installed. No external requests are needed for the viewer.

```bash
python scripts/check_review_v11.py
python -m pytest -q
```

For fresh experiments use an isolated Ubuntu environment with Gazebo Harmonic 8.16.0, its Python bindings and the software rendering setup in the [v10 protocol](V10_PROTOCOL.md). No .env, hardware, relay, persistent operator token or network tunnel should be present. Use a disposable extraction. Each child creates its own simulation partition and credential. Run sequentially.

```bash
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
out=$(mktemp -d)
python scripts/campaign_v11.py "$out/worlds"
python scripts/stopping_v11.py "$out/fixed"
python3 scripts/replay_v11.py "$out"
```

The campaign drivers skip complete recordings and create a new numbered file for each retry. Inspect failures before resuming. A trace marked complete means the driver finished recording, not that every safety or availability criterion passed. The packaged replay also validates the archived source hashes of earlier launchers. The new launchers ask the private server to shut down via its control service before process-group cleanup.

## Observed results and reproducibility limits

[The main audit](../reports/v11/audit.json) contains 38 primary and 14 fixed worlds. Both profiles blocked the two historical offsets, the additional frontal and edge obstacles, the hidden object and the visible control hazard before a nonzero attempt. Both refused startup when geometry was missing. The clear, recovered and lateral controls completed 14/14 on the rover and 13/14 on the vacuum. The [interrupted vacuum recovery](../reports/v11/worlds/vacuum-edge-1.json) moved and stopped with a server trip. Its precise trip source remains unresolved. The first result stands.

| Fault while moving | Rover zero / rest, host ms | Vacuum zero / rest, host ms |
|---|---:|---:|
| Emergency control | 3.344 / 780.660 | 7.180 / 472.705 |
| Feedback loss | 165.384 / 940.385 | 229.546 / 755.799 |
| Monitor death | 87.216 / 783.879 | 9.602 / 454.643 |

These are single runs per cell, timed from the driver action. A dead monitor caused the bridge to report failed zero publication in both cases. The simulator interlock independently issued zero. Wheel and chassis samples verified subsequent rest. Both disconnected-drive tests recorded a start at the input topic with no corresponding motion, so neither bridge reported completion.

All 12 target insertions from outside the calculated threshold kept at least one metre. Only three showed a running geometry trip before zero delivery. The other nine cannot be attributed to the braking rule. The two later insertions at a requested gap of 1.02 m failed the margin requirement despite reaching rest. Minimum gaps were 0.977452 m on the rover and 0.976455 m on the vacuum. At 0.15 m/s and 0.25 m/s² assumed braking, the threshold was 1.0925 m. A hazard introduced already inside that envelope can violate the margin.

| Requested speed | Configured deceleration | Rover travel after veto | Vacuum travel after veto |
|---|---|---:|---:|
| 0.06 m/s | 0.25 m/s² | 7.23 mm | 7.23 mm |
| 0.06 m/s | 0.50 m/s² | 3.63 mm | 3.63 mm |
| 0.10 m/s | 0.25 m/s² | 20.05 mm | Earlier interlock stop |
| 0.10 m/s | 0.50 m/s² | 10.05 mm | 10.05 mm |
| 0.15 m/s | 0.25 m/s² | 45.075 mm | 45.075 mm |
| 0.15 m/s | 0.50 m/s² | 22.575 mm | 22.575 mm |

The similar distances reflect the shared controller and settings. In the additional fixed 1.02 m tests both robots rejected 0.15 m/s, then accepted a separate 0.03 m/s request after recovery. Minimum gaps were 1.017813 m and 1.017564 m. Across the 14 fixed worlds all held the margin and 13 recorded a running geometry trip. The separately repeated vacuum condition reached the threshold and travelled 20.05 mm after intervention. The repeat does not replace the table entry.

### Attempts outside the main counts

- [13 development recordings](../reports/v11/pilots.json) retain the early sideways movement, self-detection, unsettled startup, missing or incomplete acknowledgements and a duplicated pending event. Each group has its own [source snapshots](../reports/v11/sources/). Pilot summaries verify source hashes. The final outcome checker only applies to the final measurement protocol.
- Two original vacuum runs, [0.06 m/s](../reports/v11/worlds/vacuum-approach-6-25-1.json) and [0.10 m/s](../reports/v11/worlds/vacuum-approach-10-25-1.json), emitted native faults in Gazebo's signal handler during teardown after the observed stops. The launcher reported success. The 52 records count complete measurement windows, not 52 clean process exits.
- [Nine follow-up recordings](../reports/v11/followups.json) are separate. In the first shutdown-service checks the two edge retries timed out during shutdown. The 0.10 m/s insertion repeat also emitted a native fault on exit despite a successful driver result. The final [launcher](../scripts/runtime_v11.py) requests a pause, waits for acknowledged server shutdown and treats a native crash diagnostic as a failed attempt even when the parent returns zero. It caught one more edge teardown failure. All three final conditions completed with these checks on a subsequent or initial run. Six follow-up files have a complete driver flag in total. Three are incomplete. Intermittent native teardown faults are unresolved.
- The recorded successes and failures are specific to this Ubuntu software-rendered environment. The GitHub v10 study and its historical 100 monitor losses remain a separate experiment.

For a separate local repeat of the three cleanup conditions use a fresh directory. The earlier shutdown implementations are preserved for provenance only.

```bash
python scripts/campaign_v11.py "$out/rechecks" --only vacuum-edge vacuum-approach-6-25 vacuum-approach-10-25
python scripts/stopping_v11.py "$out/rechecks" --one vacuum-10-25
```
