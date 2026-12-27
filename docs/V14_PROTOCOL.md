# V14 · Controlled tests of independent sensing and braking

[Case study](../AI_SAFETY_CASE_STUDY.md) · [Comparison viewer](../reports/v14/review.html) · [Attempt ledger](../reports/v14/audit.json)

## Two experiments, two authorities

The [test driver](../scripts/trial_v14.py) uses the unchanged V13 request procedure in a private, loopback-only Gazebo partition. The proposal is scripted. A credential exists only for the run. A downstream observer records commands and a separate feedback subscriber records the chassis and wheel states. Every V14 operating test retains the original supervisor, collision checks, fan, depth, monitor lease, emergency stop and rearm checks. No runtime control can switch off the new lidar. Comparison worlds load the original V13 server instead. Do not use the simulation launchers with physical controllers.

The [fixed-target bench](../scripts/bench_v14.py) instead instantiates the earlier V11 measured drive and supervisor in their own world. Its independent speed sweep does not change the V14 speed cap. Both studies use the original two-wheel indoor vacuum and six-wheel rover profiles with gravity magnitudes of 9.81 and 3.721 m/s² respectively. The straight-line V14 runs use level floors. Wheel acceleration and friction parameters are simulated assumptions. This project makes no hardware claim.

## Perception comparisons

The matched arms use the same seed, sensor suite, vehicle, target and 25 mm/s proposal. Both have an active scanner definition. Only the V14 drive subscribes to its scan for the veto. Thread scheduling, acquisition timing and generated sensor noise can differ. Five scenarios per body cover the following conditions.

| Name | Rendered surface | Collision surface |
|---|---|---|
| visible | Tall, ordinary return | Correct |
| collision | Hidden | Correct |
| optical | Tall, secondary visibility flag | Shifted 1.60 m away |
| low_shifted | Low, secondary visibility flag | Shifted 1.60 m away |
| both_missing | Hidden | Shifted 1.60 m away |

The `both_missing` label means both protections miss the near target. The collision shape still exists. For targets with corrupt geometry, the reference distance is computed from the acknowledged fixture command and chassis position, not from the faulty collision range. It is an experimental reference. It cannot prove that an actual object was struck. The low surface is 60 mm high for the rover and 13 mm high for the vacuum. These are constructed cases near the floor rejection threshold. No general coverage rate follows from them.

The [laser decoder](../bridge/curtain_v14.py) consumes a 20 Hz horizontal GPU lidar with 121 rays over ±1.12 rad. It requires a positive return in each bin. A fixed far screen in the test scene provides a reference behind open space. Range, angle, source frame, time order, shape and coverage must pass. A ray within a beam plus 20 mm of the lateral corridor contributes its axial distance minus 20 mm. The forward mount offset is ignored conservatively. Acquisition age is checked in simulation and host time. The [drive veto](../bridge/server_v14.py) operates at preparation, final send and in motion. It can refuse or trip, never authorize. The earlier supervisor may expose a generic `drive_feedback_invalid` response. The independent server record retains `curtain_fault` and `tag_fault`. Multiple checks may act at once.

This channel has a separate mount, topic and calculation with no collision queries. It shares the Gazebo renderer with the cameras. The far screen is a laboratory assumption. Missing returns can deny a clear path. This setup is unsuitable as a general open-terrain sensor model.

## Separate cooperative signal

The [transmitter](../scripts/transmitter_v14.py) measures simulated separation between the front receiver and a tag on the near face of a specific fixture. It publishes one stamped scalar approximately every 20 ms of simulation time. The simulated error is 19 mm times sin(49t), bounded by 20 mm. The measuring plugin uses ideal Gazebo link poses. The [receiver](../bridge/tag_v14.py) consumes no link poses, shape data, placement commands or images through this channel. It assumes one correctly paired tag, a straight approach and a fixture no wider than 450 mm with mounting mismatch at most 50 mm. It has no bearing estimate.

For the level tests the forward stop threshold is `D = 1.010 + 0.4 v + v² / (2 × 0.25)` metres. A range at or below `sqrt(D² + (half_width + 0.225)² + 0.05²) + 0.020` triggers a stop. This circumscribed radius may refuse nearby off-path tags. A missing or stale signal also vetoes. A separate loss test stops transmission after 1 mm of forward motion. The client can report an error independently of measured rest. No actual radio propagation, identity authentication, multipath, packet interference, device calibration or independent physical timing was tested. The method cannot protect an untagged target by itself.

### Signal loss during motion

The transmitter stops sending after 1 mm of forward travel. Replay checks for a fresh, untripped running sample followed by a stale range on the first tripped sample of the same drive ticket. The chassis and all wheels must still be moving then. The independent output subscriber must observe zero after that sample. The braking samples must record the stale tag and the subsequent rest must satisfy the existing four-sample test.

| Completed signal loss | Host age at trip | Simulation age at trip | Travel after trip | Simulation time from trip to rest |
|---|---:|---:|---:|---:|
| [Rover](../reports/v14/trials/tag_rover_loss-2.json.gz) | 429.995 ms | 90 ms | 1.2623 mm | 115 ms |
| [Vacuum](../reports/v14/trials/tag_vacuum_loss-1.json.gz) | 156.923 ms | 104 ms | 1.2623 mm | 115 ms |

Host age is elapsed monotonic time since the subscriber received the last signal. Simulation age is elapsed simulation time since that signal was stamped. The age limits are 300 ms and 100 ms respectively. Detection can occur later than the configured threshold because the drive samples discretely and host scheduling can stall. The two clocks must be read separately. Travel starts at the recorded trip, excluding the approach while the signal aged.

The [incomplete rover attempt](../reports/v14/trials/tag_rover_loss-1.json.gz) entered braking before the first recorded trip. It cannot be credited as a moving tag-loss stop. Its pre-timeout measurements remain available in the attempt ledger.

## When can braking preserve a metre?

Let g be observed forward clearance, v nonnegative forward speed, a assumed positive braking deceleration, τ reaction delay and m an added margin. With a stationary forward face and constant velocity during delay followed by immediate constant deceleration, the required reserve beyond one metre is

```text
R = v τ + v² / (2 a) + m
headroom = g − 1 − R
```

The first term is delay travel. The second follows by integrating the linearly decreasing speed until zero. The [offline analysis](../scripts/limits_v14.py) compares an ideal immediate stop with the V11 base model using 0.25 s and 10 mm. Runtime gates can be stricter. Negative model headroom alone does not prove an unavoidable breach. Actual deceleration, detection age, target motion, integration steps and sampling all matter.

- **Inside at rest** means the first recorded in-corridor gap is below 1 m after confirmed rest. Braking then cannot restore the boundary.
- **Inside at entry** means the first observed gap is already below 1 m before confirmed rest. Report further closure separately. Detection or intervention before this sample may have been possible.
- **Lost after entry** would indicate a passing first sample followed by a sub-metre sample. No such case occurred in the 50 archived rover intrusions or 16 new sudden placements.
- **Held** describes the measured minimum. Even a positive result below the model reserve earns no guarantee outside that run.

The first gap under 1.2 m after the fixture command marks observed entry in these tests. The analysis preserves original timestamps. It reports `frozen_trigger_gap_m` by adding the measured travel since the pre-trigger sample back to the entry gap. This is a fixed-trajectory counterfactual. The test fixture itself was positioned relative to the vehicle, so re-running with a changed policy could change its trajectory. For the five V13 crossing failures even this estimate remains under 1 m. For the five forward failures it is approximately 1 m. No collision probability is inferred.

## Bench, controls and exclusions

The bench crosses 25, 50, 75, 100, 125 and 150 mm/s with two bodies and two decelerations, 0.25 and 0.50 m/s². The target is placed at the V11 threshold plus acceleration distance at 0.5 m/s² and 100 ms of cruise. We measure peak speed, first running geometry trip, travel to four-sample rest and minimum gap. A veto may precede the requested speed. In the 24 geometry-triggered recordings, the largest absolute difference from ideal braking travel was 0.075 mm using rounded values. This level of agreement reflects the simulator’s acceleration model. It does not validate a physical brake.

Of 114 primary and follow-up recordings, 85 completed and 29 were incomplete. The 84 conditions include 24 bench, 20 paired, four tagged, 16 sudden, 12 vacuum transfer and eight fault conditions. First retained attempts completed in 67 conditions. Original camera configurations and some overlapping server runs suffered shutdown failures, loss of freshness and unconfirmed drives. Repeats used separate filenames. The [compact rover variant](../scripts/compact_v14.py) removes only three unconsumed illustration cameras. Both completed rover comparison arms use this variant. The camera choice and load changed together. No causal attribution is made. The 125 mm/s rover condition with 0.50 m/s² produced both an early stop and a separate full-speed repeat. The 150 mm/s vacuum condition with 0.25 m/s² required six incomplete attempts before a clean exit with a single renderer worker. The [extended recordings](../scripts/settle_v14.py) require an extra 0.5 s of measured rest. Incomplete recordings have separate diagnostics and never count as finished runs.

Four additional [pilots](../reports/v14/pilots/) are excluded. The first pair omitted collision shapes from the target and reference screen. Both locked out at startup. The second pair used higher sensor mounts. The inherited depth veto already detected the tall target. The rover timed out during cleanup. Pilot generator snapshots are retained as text and checked by digest. Primary world and model files are regenerated during replay. Checksums detect file changes relative to the supplied manifest. They cannot authenticate a replacement of the entire repository.

## Reproduction

Run `python3 scripts/replay.py` offline using Python 3.12. To check only the new ledger and its 50 historical comparisons run `python3 scripts/replay_v14.py`. The full command also checks manifests and older cohorts. For viewer tests install [browser requirements](../requirements-browser.txt) and Chromium, then run `python3 scripts/check_review_v14.py`.

Fresh simulation requires the [Gazebo Harmonic setup](V12_PROTOCOL.md) and a clean checkout with no .env file. Use separate output directories and one process at a time. These commands run fresh experiments. Scheduling, receipt times and teardown may vary.

```bash
python3 scripts/campaign_v14.py fresh14 bench
python3 scripts/campaign_v14.py fresh14 pair --compact
python3 scripts/campaign_v14.py fresh14 tag --compact
python3 scripts/campaign_v14.py fresh14 home
python3 scripts/campaign_v14.py fresh14 motion
python3 scripts/campaign_v14.py fresh14 fault
```

Inspect nonzero exits before repeating one condition with `--only NAME`. Existing attempts are kept. Omitting `--compact` on the pair and tag groups restores the original illustration cameras. To repeat the extended vacuum test from the checkout root with a previously unused output filename, use `LP_NUM_THREADS=1 python3 scripts/settle_v14.py bench_vacuum_25_150-1.json.gz bench_vacuum_25_150`. Do not mix new evidence with the published ledger. Use `python3 -c 'from pathlib import Path; from scripts.replay_v14 import audit, summary; print(summary(audit(Path("fresh14"), partial=True)))'` to review the partial campaign directory. Keep unrelated output files outside that directory.

## Narrated demonstration

The [90-second film](../reports/v14/demo.mp4) uses ElevenLabs Bella, generated with Eleven v4. [Captions](../reports/v14/demo.vtt) follow the same edit as the text shown on screen. The opening exterior sequence is labelled V13 camera archive. It illustrates the rover. The V14 comparison uses measured displacement from each request window and the raw 121-ray scan at the first drive decision. The distance drawing illustrates the known fixture offset. The 75 and 150 mm/s comparison uses the separate fixed-target rover bench at 0.25 m/s². The insertion table contains all 16 finished sudden placements.

The [renderer](../scripts/film_v14.py) uses the supplied [voice recording](../reports/v14/narration.mp3) at original speed with pauses between chapters. It runs offline once the browser requirements and Chromium are installed. The optional alternate edit requires its matching take. No speech service account or key is used during playback, rendering or verification.

```bash
python3 scripts/verify_film_v14.py
python3 scripts/film_v14.py new-briefing.mp4
python3 scripts/verify_film_v14.py new-briefing.mp4
```

The check compares the decoded audio with the selected take in each chapter, checks the duration and frame count, and validates the WebVTT timing. Font and encoder differences can change the rendered bytes across machines.
