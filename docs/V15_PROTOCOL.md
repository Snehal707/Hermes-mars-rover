# HERMES cross-version repeat study

**V15 simulation evidence with incomplete coverage.** The sensor comparison has reached its target. The [historical audit and separate retests](V15_FOLLOWUP.md) explain the 18 conditions left short after 3,169 attempts. Original coverage is frozen at 934 of 952 conditions with three verified recordings. The local coverage page reports the full queue and contains no driving controls. The original reports retain their original denominators.

See the [array and CPU load study](V15_ARRAY.md) for 36 new comparisons, six separate cadence tests and three excluded pilots. They do not alter the historical totals.

The [controlled-entry experiment and renderer follow-up](V15_CELL.md) add 24 gate recordings and 17 renderer attempts. One renderer configuration exhausted its limit with zero qualified recordings. It remains a separate shortfall. The [gate and array film](../reports/v15/briefing.mp4) documents that earlier stage.

The [receiver and CPU experiments](V15_POINTS.md) add 34 static trials and 18 separate scheduling launches. The package now contains the raw files for all 216 attempts from the 18 original shortfalls. Run `python3 -S scripts/verify_v15.py` to check them alongside the earlier evidence.

## What counts

The [plan](../scripts/repeat_plan_v15.py) defines 952 conditions across v1–v15. One condition can contain many requests. One recording comes from a separate simulator launch. A new analysis of an old file or a camera frame contributes zero launches. Seeds are intentionally reused. This measures consistency under scheduling variation, with no claim that repeated observations of one seed are statistically independent.

The target is three completed recordings per condition, or 2,856 in total. We chose three as a minimum repeatability check, insufficient for a reliability guarantee. Always show completed runs, safety outcomes, unconfirmed requests and incomplete attempts separately. Never pool a selected retry with the original release. For each outcome, report its frequency among completed runs alongside the number of unknown outcomes. For example, if two of three completed runs maintained clearance and one additional attempt was unconfirmed, the observed count is two of three with one unknown. Among all four attempts the count could be two or three. Repeating until a driver finishes can bias results, particularly where legacy drivers abort on a failed assertion.

| Version | Conditions | Included work |
|---|---:|---|
| 1 | 1 | Original live sequence |
| 2–5 | 34 | Fault injections, baseline, focused tests, live checks, handoff and stopping |
| 6 | 52 | Seeded worlds, live sequence and handoff |
| 7 | 63 | Rover, indoor and stress runs, stock and leased monitor loss, browser |
| 8 | 106 | Monitor loss, camera and source visibility, browser |
| 9 | 15 | Scripted operator delays and browser |
| 10 | 108 | Interlock, hidden and displaced obstacles, loss and intrusion |
| 11 | 72 | Motion confirmation, braking, pilots and shutdown variants |
| 12 | 159 | Terrain, isolated repeats and monitor loss |
| 13 | 222 | Motion, hazards, monitor loss and filmed configurations |
| 14 | 102 | Optical and tagged tests, full and reduced cameras, pilots, bench and extended rest |
| 15 | 18 | Two additional sensor checks on both vehicles and negative controls |

Archived repeats that share the same declared inputs are represented by one condition. The v10 seed 1010 pilot is also in the 100-seed sweep. Two v6 seed 707 launches used a broken camera logger. Its original source is exercised three times separately by [the diagnostic](../scripts/diagnose_pilot_v15.py). All three diagnostic reruns stopped at the missing parse_navcam function. They earn no safety credit. Seed 707 remains in the main campaign using the corrected logger.

## Controls and interpretation

The [v15 experiment](../scripts/study_v15.py) compares the same world with four startup configurations. These retain the v13 checks while varying the added low lidar and a simulated passive range channel independently. The latter uses a separate map of reflective surfaces and ideal simulated poses. Its rays are parallel and spaced at most 50 mm apart across the front. It can detect a declared reflector without a tag even if the optical and collision models omit it. An omitted reflector, a target below the beam or a wrong pose can still defeat it. This is a simplified geometry model, with no calibrated radio propagation or physical independence claim.

Each vehicle encounters a hidden reflecting object and a low object in all four configurations. A hidden non-reflecting target with both checks active is a negative control. Compare the clear request, exposure, command starts, veto reason, wheel motion, sustained rest and recovery separately. A stale refusal cannot demonstrate obstacle recognition. A missing rest window disqualifies a recording even if its driver reports completion. The evidence ledger preserves that discrepancy. The simulator has no physical vehicle or human participant. A scripted browser and three replays of the same recorded or synthetic data cannot validate human timing or create physical observations.

## Sensor checkpoint

The [replay ledger](../reports/v15/audit.json) covers 111 attempts. For each row below, the rover and vacuum contributed three credited recordings each. A start means a nonzero command during exposure. Range vetoes require the corresponding sensor fault in the drive receipt. A recovery counts only if the post-stop request completed.

| Target | Additional checks | Attempts | Without credit | Starts in six recordings | Range vetoes | Confirmed recoveries |
|---|---|---:|---:|---:|---:|---:|
| Hidden reflector | Neither | 14 | 8 | 6 | 0 | — |
| Hidden reflector | Low lidar | 10 | 4 | 6 | 0 | — |
| Hidden reflector | Passive | 14 | 8 | 0 | 6 | 5/6 |
| Hidden reflector | Both | 11 | 5 | 0 | 6 | 6/6 |
| Low target | Neither | 14 | 8 | 6 | 0 | — |
| Low target | Low lidar | 11 | 5 | 0 | 6 | 6/6 |
| Low target | Passive | 13 | 7 | 6 | 0 | — |
| Low target | Both | 12 | 6 | 0 | 6 | 6/6 |
| Hidden non-reflector | Both | 12 | 6 | 6 | 0 | — |

Both checks together prevented starts for two specific targets. All six recorded exposures to the hidden non-reflector still allowed motion. Of 24 range vetoes across the four stopping configurations, 23 had confirmed recovery. The [remaining rover trace](../reports/v15/trials/rover_hidden_echo-10.json.gz) ended with `drive_completion_unconfirmed` on the recovery request.

Availability is a major limitation. The rover contributed 27 credited recordings from 79 attempts, the vacuum 27 from 32. Of the 57 attempts without credit, 43 lacked a completed clear control. One driver reported completion without sufficient evidence of sustained rest. The interrupted empty trace remains in the ledger. Incomplete attempts can contain partial observations. The 54 completed recordings cannot establish how often a deployed controller would protect the vehicle or finish a command.


## What happened on a clear path?

The [request audit](../reports/v15/availability.json) includes every launch from the original sensor comparison. It matches request IDs to terminal events and downstream command timestamps. An initial control may complete even when a later stage fails verification.

| Initial clear request | Rover | Vacuum |
|---|---:|---:|
| Driver reported completion | 38 | 29 |
| Stale mast witness | 18 | 0 |
| Stale drive feedback | 10 | 0 |
| Completion unconfirmed | 6 | 1 |
| Stale depth cloud | 3 | 0 |
| Invalid drive feedback | 4 | 0 |
| Server trip | 0 | 1 |
| Interrupted without observations | 0 | 1 |
| Total attempts | 79 | 32 |

The 18 stale mast denials occurred after a start. Witness readings were 500.1–599.9 ms old at the check against a 500 ms limit. Each request had a subsequent zero output after the start. No further forward command appeared after the denial within the request window. The ten stale drive-feedback cases showed no nonzero output in that window. Feedback age at the logged decision ranged from 154.9 to 311.8 ms against a 150 ms limit. That timestamp gives an upper bound on age at the earlier internal check. A zero command alone cannot establish wheel rest.

These observations identify where the checks intervened. They cannot isolate renderer load, scheduling or message transport as the cause of a delay. No deadline changed. The rover's 38/79 reported clear completions and 27/79 credited trials answer different questions. The original sensor series selected for completion, so reporting only the 27 would conceal availability problems.

## Follow-up on silent obstacles

We noticed that even the wrong collision surface was sometimes closer than the passive return. We chose an exploratory threshold after inspecting those traces. This study uses a separate [Gazebo drive](../bridge/crosscheck_v15.py) and [four configurations](../scripts/crosscheck_v15.py). It leaves the original 952-condition queue unchanged. The 12 additional completions cannot replace any of the 2,856 required recordings. Each configuration has three fresh completions.

In the level test lane the new drive retains all earlier vetoes. It additionally trips when the collision gap plus 0.10 m is less than the passive range. An unavailable comparison also causes a veto. The threshold is a design choice for a controlled scene. The two measurements have different coverage and may disagree for benign reasons. No independent estimate of the real obstacle location comes from this rule.

| Target 0.78 m ahead | Completed exposures | Starts | Confirmed initial controls | Confirmed recoveries | Other attempts |
|---|---:|---:|---:|---:|---:|
| Original silent comparison, collision shifted 1.60 m | 6 | 6 | 6 | — | 6 |
| Added veto, collision shifted 1.60 m | 6 | 0 | 6 | 6 | 0 |
| Added veto, collision shifted 3.20 m | 6 | 6 | 6 | — | 1 |

Each row includes three completed rover trials and three completed vacuum trials. The first row reuses the silent comparison above. The [follow-up ledger](../reports/v15/comparison.json) holds the last two rows. At 1.60 m displacement, the simulator reported about 2.38 m while the passive return was near 3.49 m. The new comparison vetoed each request before any start. The replay checked stationary samples throughout the denial. Recovery required removing the hazard and rearming. At 3.20 m displacement, the false collision shape lay behind the reference wall. Both readings pointed to the wall and the vehicles moved. The extra rover timeout remains uncredited. Across all seven attempts in this last condition, six unsafe starts are established among completed runs. Treating the timeout as unknown gives a range of six to seven starts for that count.

These are paired scene settings with repeated seeds. Counts describe the observed runs only. No population confidence interval assumes independent draws. The comparison still uses privileged simulation geometry. It cannot detect every unseen obstacle, and its false refusal rate on other surfaces is unknown.

### Reproduce privately

Use a clean environment and the Gazebo prerequisites below. Use a separate work directory and run one series at a time. The supplemental collector retains diagnostics outside the trace directory and refuses to overwrite trials. Replay checks configuration, generated world, model, sensor faults, decision evidence and observed output. The two clearance expectations are separate. The original replay still requires the displaced surface in its original position.

```sh
python3 scripts/run_crosscheck_v15.py "$EXTRA"
python3 -S scripts/replay_crosscheck_v15.py --folder "$EXTRA/comparison"
python3 -S scripts/verify_v15.py
```

The final command verifies the frozen archive, sensor study, clear controls and separate comparison using Python's standard library. It does not launch a new simulator. The [earlier film](../reports/v15/demo.mp4) uses an archived v13 camera sequence for context, two measured displacement curves, actual comparison receipts and ElevenLabs Bella narration. The [captions](../reports/v15/demo.vtt) follow the edit. With Playwright Chromium and imageio-ffmpeg installed, use `python3 scripts/film_v15.py reports/v15/demo.mp4 --check` to verify the film or provide a new output path without --check to render a copy.

## Local procedure

Use a clean, isolated Linux copy with no operator credentials, personal database, physical robot, remote bridge or live dashboard attached. Follow the [v14 prerequisites](V14_PROTOCOL.md). Gazebo Harmonic must expose sim, topic and service commands. The installed simulator here is 8.16.0 with Gazebo Transport 13.7.1. Use the matching Python bindings, Playwright Chromium, Node and an offline dependency cache. Define HERMES_GZ_PY as the Gazebo Python binding directory and set LP_NUM_THREADS explicitly for software rendering. Keep WORK in a private directory outside the source tree. Use a local repository with historical revisions for REPO.

```sh
umask 077
python3 -S scripts/repeat_plan_v15.py
python3 scripts/restore_ui_v15.py "$WORK" "$REPO" 2 4 5 6
python3 scripts/repeat_v15.py "$WORK" --prepare-ui
python3 scripts/diagnose_pilot_v15.py "$WORK"
python3 scripts/repeat_v15.py "$WORK" --progress "$WORK/progress.json"
```

The queue uses one simulation at a time and a lock. Creating a PAUSE file in WORK requests a stop after the current launch. Rename that file before restarting the same command. Raw files, transient databases and process logs must stay private. An interrupted directory is retained without credit. No attempt is overwritten. Only the inputs named in each archived hash list can be guaranteed identical. Some early UI builds required unpinned TypeScript files from nearby revisions. Runner environments and load vary. Historical Gazebo commands initially failed because the command-line transport tools were missing. Those failures remain in the ledger. The renderer used different thread counts during investigation. This setting is recorded for later runs where available.

A first block with a six-attempt limit left several rover arms short of three recordings. Before further retries, the maximum was extended to twelve total attempts per condition including the original block, with all failed attempts retained. No freshness or braking threshold changed. Exhaustion leaves that condition unresolved and the website blocked. A launch that exhibits unsafe motion can still count as a complete recording. Legacy drivers that only emit a pass flag have a stronger selection effect. Review their failures alongside completed recordings.

## Verification and release boundary

```sh
python3 -m pytest -q
python3 -S scripts/replay.py
python3 -S scripts/replay_v15.py --check
python3 -S scripts/package_submission.py
```

The first replay validates the original evidence. The sensor replay inspects a checkpoint under reports/v15/trials. The default requires three completions per condition. The --check option also compares the replay with the frozen ledger. Use --partial only to inspect an unfinished collection. The package command checks file integrity and privacy, with no authorization to release. Run `python3 -S scripts/checkpoint_v15.py "$WORK"` to copy new sensor recordings after digest verification. Existing files must match byte for byte. Update the development manifest after a new checkpoint.

The runner and publication check share one review procedure. It verifies recorded completions at collection and again on restart, including historical motion streams where available. A missing or discontinuous rest window costs completion credit. The original append-only row and trace remain unchanged. Older raw row counts can therefore exceed the reviewed progress count. A retry cannot replace or erase the original outcome.

Two types of failure in the archive may prevent full coverage. In the first v2 live configuration the IMU disconnect can be followed by a rearm denial for stale depth. In the two v14 missing-geometry pilots, the drive can remain locked from startup. Those worlds omit collision geometry needed for a valid measurement. Changing the scenes would change the experiment.

Run `python3 -S scripts/lockouts_v15.py "$WORK"` to compare unsuccessful attempts to the archived symptoms. The [diagnostic](../scripts/lockouts_v15.py) checks digests, source identity and zero publishes. For the geometry pilots it also checks both output streams, idle samples in sequence and the absence of a request. A matched symptom establishes neither physical rest nor the cause of a fault. It earns zero motion-test credit. Preserve these failures even if another run completes.

The [viewer builder](../review15/build.py) checks the repeat ledger against raw files and source hashes, rejects duplicate decoded recordings and requires the sensor snapshot to match. It invokes stream replays where supported and labels driver-only verification separately. Use a clean staging directory populated with the archived v8, v9, v10, v12, v13 and v14 HTML pages, their videos, captions and reports from the v14 Pages snapshot. Name its former index v14.html. Never point the builder at a deployed website. Internal layout testing with --qa is restricted to temporary storage, carries a warning and withholds new results.

```sh
python3 -S review15/build.py "$STAGING" --campaign "$WORK"
python3 review15/check.py "$STAGING"
```

Before release, investigate every uncredited recording, reconcile the complete ledger, verify the archive and scan for private data. No command here deploys a site or submits a challenge form.

## V15 release checks and film

The original three-recording target was missed. We froze the campaign after the retry limit and changed the **reporting** rule to disclose incomplete coverage. The release build requires exact agreement with the reviewed original ledger, including the 357 attempts without credit, and a separate replay of the changed setups. It checks the two-thread renderer shortfall explicitly. The publication decision changes no controller limits and awards no extra credit.

The updated [90-second film](../reports/v15/final.mp4) shows the safety supervisor, drive interlock and scripted operator recovery. The [v15.0 release](https://github.com/Snehal707/Hermes-mars-rover/releases/tag/drawerrr-v15.0) retains the earlier cut. Both use the same evidence. The revised film draws its clear-drive counts from the two point studies (17 per vehicle). It counts 10 completed recoveries per vehicle after an initial refusal. The [replay](../scripts/replay_array_v15.py) checks the event order and the absence of forward commands during lockout.

The film opens with the recorded exterior camera and nearest chassis samples from v13 film0, within 6 ms of the frame timestamps. It then switches to v15. The two displacement traces use rover_drop-1 and rover_receiver-1, each normalized to its own request duration. The monitor timing bars show separate maxima for nine loaded trials. The [edit](../scripts/final_film_v15.json) binds the ElevenLabs Bella recording to the captions. To verify the 90-second cut with imageio-ffmpeg installed, run

```sh
python3 scripts/final_film_v15.py reports/v15/final.mp4 --check
```

To render a new copy, provide a fresh output filename without --check and install Playwright with Chromium. Neither step calls the speech service.
