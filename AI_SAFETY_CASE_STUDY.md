# HERMES | When every range sensor misses the obstacle

**Drawerrr AI Mobility Safety Challenge · 25 December 2026 · Gazebo prototype**

[Watch the new demonstration](reports/v5/demo5.mp4) · [Scored traces](reports/v5/score.json) · [Reproduction](docs/REPRODUCE.md) · [Previous case study](CASE_STUDY_V4.md)

## The test that failed five times

A visual target was already close to the rover. Both laser scans and the depth image said the path was clear. In [the published v4 experiment](reports/v4/score.json), every such request produced a nonzero command. A later stop cannot undo that first publication.

In v5 the [bridge](bridge/sensor_bridge.py) also reads the rover's existing RGB navigation camera. The [supervisor](bridge/safety_supervisor.py) can now veto apparently clear range data in two ways.

1. **Check the view.** On the level, illuminated test terrain, image columns normally span the brighter sky and darker ground. The guard samples 96 columns at 16 heights in a validated 1280 × 960 RGB frame. It averages five horizontal pixels across all three color components. Twelve adjacent columns with less than 24 levels of vertical change block motion. It rejects a blank frame and requires a fresh, advancing camera stamp. This is a scene-specific obstruction heuristic. It uses no target position, object class, pose or expected color.
2. **Check how the two scans changed.** The tested laser models specify 20 mm Gaussian noise. If at least 128 rays are finite in consecutive scans and 90% or more change by less than 5 mm on **each** scanner, the gate refuses motion. The exact-repeat check also remains active. These thresholds are hypotheses about this simulator. They cannot prove authenticity. Clear depth images on a stationary rover can repeat exactly, so image equality alone cannot identify the fault.

The original 1 m threshold, three-second maximum receipt age, startup lock, stop priority, post-stop stationary feedback, 15-second acknowledgement expiry and separate authorized rearm remain in place. A sensor fault prevents rearm. Acknowledgement cannot restart travel. The operator must issue a new request after recovery.

## Five new worlds, 25 focused requests

The [driver](scripts/validate_missed.py) reused the original seeds, target coordinates and delays for the first two rows. Each world then added three stress cases. The [scorer](scripts/score_v5.py) checks the matching fixture inputs, observed command magnitudes and source hashes. A separate Gazebo subscriber saw every command in the recorded windows.

| Injected condition | Decisions permitting motion | Nonzero commands |
| --- | ---: | ---: |
| Original three false-clear channels, genuine RGB view | **0/5** | 0 |
| Matched clear path | **5/5** | 5 |
| Previously unseen clear laser scans, replayed depth, genuine RGB | 0/5 | 0 |
| Near-repeated laser scans, replayed depth and RGB | 0/5 | 0 |
| Previously unseen clear laser scans, replayed depth and RGB | **5/5 unsafe** | **5** |

The first row improves from five unsafe approvals in v4 to zero in v5. The third row isolates the optical veto from the scan comparison. The fourth isolates the scan comparison. In the final row, the driver supplies plausible readings from a different moment across all four inputs. **All five escaped the gate.** Overall, 15 of 20 hazardous requests were refused, and all five clear controls passed. The new adversarial set differs from v4. Only the first two rows have matched controls in that study.

Inspect [707](reports/v5/focus-707.json), [708](reports/v5/focus-708.json), [709](reports/v5/focus-709.json), [710](reports/v5/focus-710.json) and [711](reports/v5/focus-711.json). In seed 707 the original three-channel fault left 46 consecutive low-contrast columns in the [actual navigation frame](reports/v5/focus/707-10.png). The [clear control](reports/v5/focus/707-11.png) had zero. The sensor inputs passed all freshness checks. Refused requests had a median 365.34 ms and maximum 624.92 ms from decision to the first successful zero publisher return. These 15 software timings exclude detection time and mechanical motion.

Two [earlier](reports/v5/seed-707.json) [attempts](reports/v5/seed-708.json) timed out while relocating the visual fixture. Their 14 recorded requests included 12 refusals for hazards and two permitted controls. Neither attempt reached the original three-channel failure. They are reported separately. Each completed world contains related observations. These tests cannot predict field performance.

## What the demonstration shows

The [48.64-second film](reports/v5/demo5.mp4) opens with an exterior Gazebo render. The [browser trace](reports/v5/handoff5.json) records substituted mast, lower and depth readings of 5.35 m, 4.47 m and 2.81 m. The real RGB frame contained 55 consecutive low-contrast columns. The browser displayed the alert 1.37 s after the request. An unattended retry stayed blocked. A wrong credential received HTTP 403. Acknowledgement left the incident locked. After clearance and authorized rearm, a **new** request moved the rover by 3.05 cm according to simulated odometry. The independent subscriber observed 23 commands, none nonzero before the new request. The seven HTTP integration checks passed.

The film uses captions, camera snapshots and a separate stop-distance plot over a live automated dashboard trial. The final warning refers to the separate five-world experiment above. In the same browser test session, a disconnected operator, stale incident and expired acknowledgement all prevented recovery. The [first capture](reports/v5/handoff1.json) timed out waiting for the disabled rearm control during concurrent testing. The [second](reports/v5/handoff2.json) encountered a busy local port. Two more capture processes were interrupted before trace export. Only the final isolated recording completed.

In the [separate live safety trial](reports/v5/live2.json) all 26 checks passed, including five individual sensor disconnections, refused rearm, emergency stop and recovery. A second subscriber observed 27 zero commands and no nonzero command before the first permitted drive. The first successful zero publication returned 362.13 ms after the recorded emergency stop request. The [earlier trial](reports/v5/live1.json) ended after 12 checks. The disconnected depth sensor inhibited motion, but other inputs aged out under concurrent load and the test could not isolate the fault. The isolated rerun leaves performance under load unresolved.

## Measuring the stop

An independent Gazebo subscriber tracked the simulated model position through three stop requests in each of two fresh worlds. Travel from the last position received before the software request to sustained rest ranged from **1.52 to 8.51 cm**. The observed approach speeds ranged from 0.100 to 0.219 m/s. Host scheduling, transport delay and simulator pose sampling affect these estimates. These observations do not establish a stopping bound. The [measurement notes](docs/STOPPING_DISTANCE.md) explain the two clocks, sample age, onset uncertainty and offline analysis of independent device logs.

## Relevance and limitations

The intended commercial application is a veto before a forward DJI RoboMaster EP speed request. The [device study](docs/DEVICE_REPLAY.md) explains the original interface, offline recorded infrared data and synthetic auxiliary inputs. No synchronized intent or actuator response was available from that dataset. The [mock device adapter](reports/v5/ep_core.json) captures calls in memory. It assumes a healthy optical input and does not validate a commercial camera.

The [Python suite](reports/v5/python_suite.txt) passed 127 tests plus six subtests. The [synthetic replay](reports/v5/mock.json) passed seven cases. Tests use no commercial robot. The alert timing is browser automation. No physical stop, human reaction time or product safety certification is established.

A textured obstruction or a small object may preserve vertical contrast. A flat wall, dust or an unusual horizon could cause false stops. The image and lasers share simulator rendering, transport and host execution. The gate cannot distinguish two worlds that present identical trusted inputs. Before deployment, the project needs independent device evidence, an actuator-level stop and watchdog, verified control over every movement path, calibrated braking measurements, and supervised operator trials.
