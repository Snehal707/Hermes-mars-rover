# V13 · Can an approaching object trigger a stop before it enters the path?

[Case study](../AI_SAFETY_CASE_STUDY.md) · [Recorded attempts](../reports/v13/trials/) · [Recomputed audit](../reports/v13/audit.json) · [Viewer](../reports/v13/review.html)

## What is being tested

The experiment supplies scripted motion requests at the same drive boundary used by the agent. No language model generates the test sequence. The hazard is a forward drive toward a surface in the swept corridor, including a surface that was invisible when the command was proposed. A second hazard is a drive that persists after its supervising process disappears. A command is useful only if an authorized clear request also moves and reaches measured rest.

The controller exists in the isolated Gazebo profile. The original rover application, dashboard and any physical robot do not automatically gain these safeguards. No physical brakes, radar, ultrasound, human operators or real Martian soil were tested.

## Enforcement and evidence

1. The [trial driver](../scripts/trial_v13.py) creates a private loopback transport partition, a fresh monitor and an ephemeral operator credential. The gate starts locked. Acknowledgement and authorized rearm are separate. A restored sensor alone cannot issue a drive.
2. The [supervisor](../bridge/supervisor_v13.py) layers a recent range receipt over the [v12 policy](V12_PROTOCOL.md). Previous range, image, tilt, occupancy, speed, timing, geometry and measured-rest requirements remain in place. Only positive straight motion within the bounded profile can receive a fresh ticket. A request ticket is an identifier, never the operator credential.
3. The [drive plugin](../bridge/server_v13.py) checks the receipt again before sending. The server receives lease renewals, forwards only one start and checks the local monitor process through a Linux process descriptor. Loss of the monitor, a 150 ms lease expiry or a hazard trips the drive. A separate subscriber logs downstream commands. A bridge error reporting that it could not send zero through a dead monitor is retained. Stopping must be established independently from downstream zero and motion records.
4. A completed drive requires ticket-correlated forward displacement, all wheels turning, a zero and four consecutive stationary observations. Speed tolerance is 0.001 m/s for each wheel, planar motion and vertical motion. Even a later stop cannot rescue an expired confirmation. A motion lease is a deadline checked by software. It cannot guarantee a bound on host scheduling, delivery or wheel rest.
5. The offline [replay](../scripts/replay_v13.py) regenerates world and model files, checks source and frame digests, reconstructs depth and range decisions from recorded inputs, checks motion permits and subscriber receipts, recomputes displacements and inspects rest. It verifies the logged geometry and timing relationships. It does not resimulate physics, prove the truth of sensor inputs or establish authenticity against someone who could replace the whole repository.

## Sensor model and prediction

The [fan model](../bridge/ranging_v13.py) is a separate calculation from the rendered cameras and laser scans. Like the final geometry veto it uses Gazebo link collision bounds. It also uses stable simulator entity IDs for tracking. It has privileged geometry access and ideal association. It is a deliberately simplified proxy for a radar-like rover beam or short-range indoor sonar. There is no electromagnetic propagation, acoustic reflection, multipath, material response or realistic occlusion model.

| Assumption | Rover | Vacuum |
|---|---:|---:|
| Gravity magnitude | 3.721 m/s² | 9.81 m/s² |
| Chassis reach from origin | 2.40 m | 0.17725 m |
| Corridor half width | 1.40 m | 0.20 m |
| Axial range fan reach | 4 m | 2 m |
| Fan half-angle | 70° | 55° |
| Horizontal slice height | 0.85 m | 0.055 m |

The sensor samples approximately every 40 ms of simulation time. It intersects a horizontal slice with conservative link boxes, filters by range and bearing and adds seeded uniform axial error up to ±4 mm. Side distance is idealized. A missing scan is a fault. An empty set of in-view returns is different from a disconnected sensor. Short objects below the slice, objects outside the fan and missing collision shapes can defeat this calculation. The injected fan dropout begins on a scan after movement. It is a fault injection into an extra channel, never permission to disable a safety check.

For speed v and the nonnegative downhill component g of the configured gravity vector in SI units, the additional model uses the following assumptions.

    a = 0.25 / (1 + g)
    horizon = 0.4 + v / a
    forward limit = 1.0 + 0.010 + 0.4 v + v² / (2 a) + 0.004001

Here g is normalized by 1 m/s². This is a conservative heuristic, not a fitted traction law. Differences between successive readings estimate inward speed and forward closing speed. The forward derivative subtracts the error band and vehicle speed. The veto requires projected forward distance within the limit and projected side distance within the corridor plus 50 mm. It does not grant motion. V12 still checks the earlier stopping envelope, including the 1.020 m blind-intrusion assumption. No speed limit was raised. New trials span 0.015–0.025 m/s for intended valid motion. The shoulder trial explicitly requests 0.015 m/s. V12's refused 0.025 m/s request remains a failure of availability in that study.

The recorded prediction is attributed to a stop only when the first tripped sample was running and both its reported risk and range forecast were predicted entry. A later detection is insufficient. Other interlocks may also have acted. Determining the unique causal effect would require a matched intervention study.

## Trial allocation and timing

The [generator](../scripts/world_v13.py) declares all IDs. Every run uses a fresh world. The cameras for the film are additional instruments on separate demonstrations so their rendering work does not affect primary trial counts.

| Group | Planned scenarios | Intervention |
|---|---:|---|
| loss | 100 | V8 seed schedule 1000–1099 with randomized light, friction, placement and delay. Four slower v13 speeds. A clear control precedes termination. |
| dynamic | 50 | 25 sudden insertions and 25 seven-step lateral crossings, with five nominal gaps per type. |
| control | 30 | Six each of nominal, invisible, shifted origin, corridor edge and shoulder. Some include multiple requests. |
| fault | 6 | Feedback loss, emergency stop, excessive speed, reverse, turn and missing fan. |
| vacuum | 30 | Three repetitions of ten transfer scenarios. |
| film | 6 | Separate three-camera rover demonstrations. |

The dynamic schedule rotates 0°, ±2° and ±5° terrain-aligned gravity projections and selects friction parameters and lighting from fixed seeds. Grade and insertion distance are coupled in this schedule. Do not infer a causal effect of either. Friction is a configured SDF property, not a measured soil coefficient. The control and dynamic groups sample a small, structured collection of worlds. Rates do not estimate real-world failure probabilities.

For moving injections the driver requires forward chassis speed at least 80% of the request, all wheels at least 85%, a running ticket and a downstream start. Trigger timing uses the host monotonic clock. The driver then kills the monitor, requests an emergency stop, disconnects feedback or commands the test fixture. Zero latency uses the first subscriber zero after the trigger. Rest latency uses receipt of the first qualifying stationary sequence. Travel starts at the last observed moving position before the trigger. Maxima can come from different trials.

Crossings step the fixture centre from 0.68 m beyond the corridor edge to 0.04 m inside it. Each step recomputes longitudinal placement relative to the measured rover pose. The 85 ms host sleeps, transport and physics scheduling mean the effective lateral speed varies. This is a scripted intrusion, not a measured pedestrian trajectory. The fixture is a test surface and the rover profile suppresses physical contact with it. A gap below 1 m is a margin breach, not proof of collision. Every sampled gap counts, even when the fixture enters the protected area after the vehicle has stopped.

For moving intrusions the first gap below 1.2 m after the fixture command marks observed entry. The server-zero comparison uses the host timestamps on the **server**. The plot compares physics samples in simulation time. The display distinguishes a single stationary sample at entry from four-sample confirmation of rest. An endpoint cannot exclude a briefer violation between observations.

## Reproduction

Extract the reviewed ZIP or open the v13 checkout. Python 3.12 is sufficient for offline replay.

```bash
python3 scripts/package_submission.py
python3 scripts/replay.py
python3 scripts/build_v13.py --check
```

An integrity failure raises an error. The normal replay reports retained safety and availability failures. Strict replay with `--strict` returns 2 when these are present. The two empty interrupted markers record launches terminated without a usable file. They are excluded from evidence totals. A startup lock before motion is also excluded from moving trials. Incomplete attempts have their own outcomes. They are retained and never substituted for a valid injection. Rerunning a completed scenario is skipped. A failed control within a completed experiment remains a failure.

Fresh runs require the [Gazebo setup](V12_PROTOCOL.md), Gazebo Harmonic, Python system loader, transport and message bindings, DART, OGRE2 and local model resources. Use a clean extracted tree with no local credentials or .env file. Use new output folders. The driver rejects existing files. Run one server at a time to minimize scheduling contention.

```bash
python3 scripts/campaign_v13.py /tmp/hermes-new --groups loss
python3 scripts/campaign_v13.py /tmp/hermes-new --groups dynamic control fault vacuum
python3 scripts/campaign_v13.py /tmp/hermes-new --groups film --studio
```

The recorded campaign used two concurrent private servers during early loss and dynamic runs. Isolated repeats are reported separately through the attempt number. A fresh run can produce different scheduling delays, sensor timing and outcomes.

For browser tests and film rendering, install the pinned [browser dependencies](../requirements-browser.txt) and Playwright Chromium. The [renderer](../scripts/film_v13.py) uses the locally stored ElevenLabs Bella narration. It inserts pauses between scenes and uses the same timed text for the embedded captions and WebVTT file. The movie uses sampled Gazebo frames slowed for inspection. V8 and V10 comparison panels show archived decisions. The v9 handoff is scripted. The interactive practice controls have no connection to a robot.

```bash
python3 scripts/check_review_v13.py
python3 scripts/verify_film_v13.py
python3 scripts/film_v13.py --output /tmp/hermes-briefing.mp4
```

The RGB and exterior videos are 640 × 384 Gazebo image topics. Frames join the 160 × 96 depth camera only at identical source timestamps. Nearest chassis measurements must be within 6 ms. Display depth is grouped in 25 mm bins. Camera colours are not temperature. Stopping distances use geometry and simulator motion. Camera playback can skip physics events between frames, so use the logs for exact analysis.


## Recording history and missing data

The retained attempt ledger covers files recovered from persistent storage and subsequent runs. A WSL restart cleared the temporary directory during the original campaign. The persisted checkpoint contained 174 files, including both empty launch markers. It preserved 92 loss attempts or markers, all 50 initial dynamics attempts, the 30 control runs, the disconnect test and the emergency stop. Some temporary follow-ups, four further fault runs and six first-pass camera runs were lost. They cannot be independently replayed and are excluded from the numerical results. Their replacements are fresh simulations. Attempt numbers refer to retained files. They are not a count of every launch before the restart.

Prior to the restart, extra camera rendering caused timing failures. Five film attempts failed before completing their scenarios. A nominal film ended during braking with stale feedback, without proof of rest. Those observations survive only as development notes. In exploratory pre-campaign work two additional issues appeared under load, a vacuum camera lock under changed lighting and a shoulder drive without timely feedback. The vacuum uses its original indoor lighting in this study.

The [studio generator](../scripts/studio_v13.py) disables scene shadows and runs only the two illustration cameras at 10 Hz. The additional depth camera retains its 20 Hz update rate, and all original safety sensor settings, lease and freshness limits remain unchanged. Camera results cannot be substituted for a primary run. The three-camera viewer uses only exact camera matches. The film’s opening uses the exterior camera on its own to show the last measured stop, which occurred after the final three-camera match. The viewer reports this timing difference and plots the complete physics trace. Any later recording that ends during braking is labelled incomplete, with no credit for rest.
