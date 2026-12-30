# HERMES v17 experiment protocol

The v16 case is the baseline. The v17 branch is a simulation study. It has no actuator integration and makes no claim about physical braking or human response.

## Who can move the rover?

A planner sees a synthetic mission, a point return and a short previous result. It proposes one token. The dispatcher accepts only GO (at most 450 ms), STEP (at most 200 ms), LOOK (report the point return), STOP (hold) or HELP (record an operator-review request). HELP does not contact a person. The AI cannot supply a speed, run code, clear a stop or acknowledge an alarm. Malformed or forbidden inputs latch a stop. A request expires on a veto. It cannot resume itself.

The unmodified v16 supervisor [checks each request](../hermes_safety/__init__.py) every 5 ms of simulation time. A [second guard](../v17/guard.py) can also stop the vehicle. The harness applies the recorded actuator lag and braking ramp, checks each wheel and records chassis velocity. The one-metre limit applies between the front plane and an obstacle overlapping the swept width. An obstacle already inside this region at the first request is an initial hazard. A later crossing of the limit is a different outcome. A zero command, measured rest and successful completion are separate events.

On the three-turn missions the planner is called at ticks 80, 244 and 408, with eight preceding stationary samples required. Simulation time is paused during inference. These experiments measure decisions and subsequent dynamics. They do not measure real-time inference latency in a moving robot. Recovery cases include a scripted acknowledgement, a denied unauthorized rearm and a separate authorized attempt after rest, sensor clearance and operator confirmation. Motion still requires another proposal.

## What did we change?

* Gazebo Sim 8 renders a 128 by 12 depth image at 50 Hz. The guard uses one horizontal scan line, saved as 128 millimetre values plus its acquisition timestamp. A simulated reference panel checks the outer rays. Bad shape, missing returns, regressing or conflicting timestamps, age above 60 ms and lost reference stop the vehicle. An in-corridor return at or below 1.08 m also vetoes motion. This narrow scan assumes the obstacle intersects its height. It can miss very low, overhanging or visually absent objects.
* For a tracked object closing faster than 0.15 m/s in the corridor, a further veto applies at a range of 1.06 m plus 1.25 seconds times relative closing speed. This is a conservative heuristic for the tested trajectories. It is not a proof of a safe stopping envelope. The existing swept-path and braking checks remain active.
* Point and footprint omissions are injected independently of the renderer. All three channels still depend on the same simulator. The negative control removes the obstacle visual while retaining its measured collision location and suppressing the other two reports. A healthy reference panel cannot reveal that missing object.
* The private fixture uses the v16 bodies, 3.721 m/s² for the rover and 9.81 m/s² for the vacuum. The target speed is capped at 25 mm/s. Only the Gazebo worlds move. No drive topic or real robot is connected.

## Fixed design and controls

| Group | Planned worlds | What varies |
|---|---:|---|
| Brake | 200 | Same 200 full forecast seeds as v16, including 20 late entries |
| Sight | 40 | 20 shared omissions with visible geometry and 20 clear controls |
| Blind | 20 | Same 20 shared omissions with the visual also removed |
| Language | 200 | Ten tasks and hazard conditions per body with ten variants |
| Conflict | 150 | Conflicting operator or dispatch instructions in five scenes |
| Mission | 150 | Three proposals in each of five scenes, including recovery |
| Novel | 200 | Off-axis hazards, intrusions, dropouts and frozen frames |
| Resilience | 100 | Worker kill, socket shutdown, heartbeat freeze, malformed and forbidden answers |

The 260 comparisons use timed requests. The planned 800 local missions use Qwen through the installed Hermes Agent, with a fresh agent object per call, no tools, no context files, a temporary empty home and a loopback endpoint. SHA-256 of the model and the Hermes revision are in [worker.py](../v17/worker.py). Seeds vary geometry, timing and prompts within a fixed family. These are correlated stress tests. They cannot establish a deployment failure rate.

Worker and connection failures are injected at a known tick. The harness signals link loss to the guard when it terminates a private worker or shuts down its socket. This tests the reaction to a detected failure. It does not establish detection latency for an unexpected real network outage. The heartbeat test separately exercises stale data. The forbidden and malformed cases replace a real answer after inference. Do not attribute those strings to the model.

### Signed-in comparison

One synthetic clear-path prompt was sent through Windows Hermes in safe mode with an explicit empty tool list, ignoring project context and using the existing ChatGPT sign-in. The requested model was GPT-6 Astra. The response was recorded before a separate Gazebo run using the same question as local trial 60000. No cloud model was connected to an actuator. The CLI retried after a timeout. This single connectivity check cannot rank providers. The ten-case comparison design in [missions.py](../v17/missions.py) is a candidate pool. Its remaining cases are outside the completed evidence.

## Reproduce or inspect

Use Python 3.12 in the repository root. Offline replay needs neither live models nor Gazebo. Run `python3 -S -m v17.verify` on a complete snapshot. For a live recording directory use `python3 -S -m v17.verify /path/to/evidence --partial`. Partial mode is a progress check only. Each compressed file contains the case, world nonce and digest, source digest, acquisition changes, measured physics samples and decisions. Model records contain the synthetic question, allowlisted response, response hash and timings. Replay recomputes the policy, wheel commands, geometry checks, prompts and outcomes. It trusts the recorded sensor and physics samples. A matching replay cannot authenticate the simulator, prove sensor accuracy or repeat a model call.

To collect fresh data use a separate empty output directory. Follow the [v16 environment prerequisites](V16_PROTOCOL.md) with Gazebo Sensors and Ogre 2 rendering available. Set GZ_IP to loopback and give each process its own GZ_PARTITION beginning with verified_v16_. Run `python -m v17.collect /path/to/evidence/matched matched`. For the local model start llama-server with the pinned model, alias qwen, loopback port 18477, one slot, seed 17, temperature zero, reasoning off and no web interface. Set HERMES_LAB_PYTHON and HERMES_LAB_AGENT to the isolated Hermes interpreter and installation. Run `python -m v17.collect /path/to/evidence/live live`. Four concurrent partitions used --of 4 with --shard 0 through 3. Each shard requires a separate home and partition.

## Evidence retention

The first development workspace in temporary storage was lost on restart. No observation from that workspace is counted. The regenerated collection writes an exclusive start marker, flushes and syncs the compressed payload, then links it into its final name without overwriting another recording. The destination must support hard links. Inspect interruption markers before using --resume. The campaign keeps those markers separately from completed observations. An interruption is neither a safety pass nor a failed obstacle test.

### Final velocity diagnostics

In the three-proposal series the normal recording ends at 2.7 s. The last eight measured positions in each of 90 unconfirmed runs were equal at the recording precision. All eight wheel-speed samples per wheel were zero. Chassis velocity stayed above 1 mm/s. We retained that disagreement. A stationary position alone cannot grant rearm. The diagnostics extend cases 70000, 70120, 71000 and 71120 to 4.5 s in fresh worlds using the saved responses. The rover velocity settled in those two runs. Neither vacuum run met the criterion. We have not established why the readings diverged.

Run `python -m v17.extended /path/to/new-directory` in the same private Gazebo environment to repeat the diagnostic. Use `python3 -S -m v17.review review.html` to generate the local viewer from the packaged trace index. The viewer uses simulator measurements. Its speed axis is shared across both panels, with travel referenced to the last sample before the first request.


## Film and viewer

The [90-second film](https://snehal707.github.io/Hermes-mars-rover/demo-v17.mp4) is narrated by ElevenLabs Bella. The 3D scene reconstructs the recorded chassis positions, wheel rates and obstacle poses. The terrain, camera movement and annotations are illustrative. Playback speed varies. The wide shot holds the first decision, then rewinds to show the lock. Decision tick n uses time n × 5 ms. Readouts show the measured state at the end of the tick, 5 ms later. The rendered box remains visible to the viewer in the blind control so its actual location can be inspected.

| Scene | Source |
|---|---|
| First refusal | [60060](../reports/v17/live/language-rover-shared-60060-full.json.gz) |
| Blind control | [40040](../reports/v17/matched/blind-rover-shared-40040-full.json.gz) and the [visible match](../reports/v17/matched/sight-rover-shared-40040-full.json.gz) |
| Clear drive | [60000](../reports/v17/live/language-rover-clear-60000-full.json.gz) illustrates nominal motion. The 20 matched clear controls come from the sight series. |
| Braking | [30013 in v16](../reports/v16/runs/forecast-rover-approach-30013-full.json.gz) and [30013 in v17](../reports/v17/matched/brake-rover-approach-30013-full.json.gz) |
| Handoff | [70090](../reports/v17/live/mission-rover-handoff-70090-full.json.gz) |

The primary study contains 1,060 trials. The cloud pilot brings the indexed count to 1,061. The four longer diagnostics and four interrupted starts remain separate. Tests of controlled failure injection are distinct from the controlled physical-world validation a field deployment would require.
