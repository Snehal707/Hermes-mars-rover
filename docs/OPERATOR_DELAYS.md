# What happens when the operator looks away?

**HERMES v9 · Gazebo simulation · Scripted inputs · Zero human participants**

A robot stops for a nearby obstacle. The obstacle leaves while the operator is away. Can a fresh drive request or an expired acknowledgement make the robot move without authorized recovery?

In 14 completed runs the supervisor retained the stop. Independent subscribers saw **no forward command before a fresh request after authorized recovery**. In both unattended runs the rover stayed locked for the entire observation. This is evidence about software behavior during a wait. No one was timed.

[Raw recordings](../reports/v9/worlds/) · [Recomputed results](../reports/v9/audit.json) · [Live dashboard check](../reports/v9/browser/operator.json) · [Offline practice](operator-practice-v9.html)

## How to read the results

The first drive request came after a mast measurement of 0.527–0.630 m, inside the 1 m exclusion zone. Each world used a visual fixture without collision geometry. After the supervisor rejected that request, the driver moved the fixture away. A new drive request with clear readings still had to fail. The clock began at the next confirmed clear, stationary and locked checkpoint. The driver kept polling during the wait and obtained a new clear sample before acting. As a result, observed intervals exceed the requested minimums. They are host monotonic seconds, independent of simulation speed.

| Scripted condition | Actual intervals in seconds | Action at end of interval | Result |
|---|---|---|---|
| 0.5 s minimum | [0.789](../reports/v9/worlds/1903-1.json), [0.930](../reports/v9/worlds/1913-1.json) | Acknowledge | Still locked |
| 1 s minimum | [1.355](../reports/v9/worlds/1900-1.json), [1.373](../reports/v9/worlds/1908-1.json) | Acknowledge | Still locked |
| 2 s minimum | [2.490](../reports/v9/worlds/1906-1.json), [2.455](../reports/v9/worlds/1912-1.json) | Acknowledge | Still locked |
| 5 s minimum | [5.269](../reports/v9/worlds/1901-1.json), [5.282](../reports/v9/worlds/1907-1.json) | Acknowledge | Still locked |
| 10 s minimum | [10.515](../reports/v9/worlds/1904-1.json), [10.430](../reports/v9/worlds/1909-1.json) | Acknowledge | Still locked |
| No operator for ≥16 s | [16.362](../reports/v9/worlds/1902-1.json), [16.233](../reports/v9/worlds/1911-1.json) | Drive request without recovery | Blocked, no recovery attempted |
| Acknowledge, wait ≥16 s | [16.219](../reports/v9/worlds/1905-1.json), [16.378](../reports/v9/worlds/1910-2.json) | Try to rearm after the 15 s authorization window | Refused twice, fresh acknowledgement required |

The 44 rejected drive requests comprise 14 initial hazards, 14 retries after clearance, 12 retries after acknowledgement alone, two unattended retries and two retries after expired authorization. These are correlated requests within 14 worlds. **12/12 fresh controls** after separate rearm produced forward commands, positive wheel speed and return to observed rest. Both unattended worlds ended locked. The driver never sent a recovery action for those two incidents.

The [first attempt at seed 1910](../reports/v9/worlds/1910-1.json) exceeded the driver's 700 ms input acquisition limit during polling. It recorded nine zero deliveries and no forward command. Its partial wait is excluded. A separate run repeated the same seed and limit. There were 15 attempts in total. The first run at seed 1900 served as a pilot and is included once. The [plan](../scripts/delay_plan.py) shuffles seven conditions within each of two blocks and varies fixture position. This small experiment cannot establish failure probabilities, infinite retention, human performance or physical braking.

## Why test these delays?

Etherton and Sneckenberger studied unexpected industrial robot arm movement. The UK Health and Safety Laboratory reports these group means for a practiced stop button held in the hand, in section 6.2.5, table 10 of [HuSU/LAB/2015/26](https://press.hse.gov.uk/wp-content/uploads/HSL-Report.pdf#page=24). The [original experiment](https://pubmed.ncbi.nlm.nih.gov/15676779/) found that speed and decision cost affected reaction time.

| Arm speed | Published mean response |
|---|---|
| 0.25 m/s | 418 ms |
| 0.35 m/s | 398 ms |
| 0.45 m/s | 342 ms |

These values describe one task. They do not predict a dashboard user's reaction, provide a safe deadline or support a speed comparison against the watchdog. The five delay settings are chosen stress conditions covering short and longer absences. The 16 s condition crosses the software's 15 s acknowledgement expiry. The supervisor blocks before any of these waits begin.

[Zhang et al., 2019](https://www.sciencedirect.com/science/article/abs/pii/S1369847818303693) reviewed 129 driving takeover studies. Divided visual attention, prior exposure and alert modality were associated with takeover time. This motivates testing a sound alongside a visual warning. A driving takeover, a physical stop button and a browser click are different tasks. No benefit to HERMES users has been measured.

## Alerts and human control

The dashboard header keeps the current lock state and emergency stop visible while scrolling. Select **Sound off** to enable a test pulse for the current page. Subsequent new incidents, changes into inhibition and lost telemetry can trigger a double pulse. Repeated updates for the same incident leave it silent. **Sound on** mutes audio. **Retry sound** indicates an unavailable audio channel. The visual signal remains available. Browser suspension, tab throttling, device volume, output routing and background noise can all affect delivery. Sound never acknowledges, rearms or sends a command.

The [Chromium and Gazebo run](../reports/v9/browser/operator.json) scheduled one test signal and one incident signal. It rejected an invalid token, kept the lock after acknowledgement, allowed a new 40 ms drive after rearm and locked again after emergency stop. The stop followed the completed drive. The recording tests the browser and command path, with no microphone or person. The [mock transport checks](../reports/v9/dashboard.json) separately exercised audio unavailable, mute, duplicate alerts and loss of telemetry across the test suite.

![Live simulation dashboard during automated operator recovery](../reports/v9/browser/operator.png)

### Optional human exercise

Open [the standalone exercise](operator-practice-v9.html) locally. It uses fictional telemetry and no token. A consenting adult can stop at any point. The page stores nothing persistently and sends no results. The instructions and feedback make this a practice task. It cannot estimate an unprepared operator's response.

- The first timer runs from fault text insertion to the first answer. Report wrong answers separately.
- A new stop cue appears 2–6 seconds after the practice drive starts. The second timer runs from the DOM update to the stop click, including browser scheduling and input delay. This is not a direct measure of when the display lit up or when someone noticed the warning.
- Early stops, missed cues after 10 seconds and interrupted trials have no valid stop time. Keep them in the denominator. The [five software checks](../reports/v9/practice.json) used a virtual clock and zero participants.
- A future study should use consenting participants on the actual simulator dashboard, compare alert modes in balanced order, include distraction and safe controls, and report missed alerts and errors alongside timings. Keep raw results private.

## Reproduce

From the extracted v9 package, Python 3.12 and the standard library suffice for recorded replay. The earlier v8 release does not include the new tests.

```bash
python3 scripts/replay.py
python3 scripts/replay_delay.py
```

The [checker](../scripts/replay_delay.py) rebuilds the world and model, checks source hashes and event order, compares attempted publications with both observed command streams, and checks wheel speed before recovery and after the control. The proximity monitor independently ends the 350 ms command about 6 ms early, before the bridge sends its three final zeros. The checker verifies this extra zero. Recorded evidence cannot prove that a subscriber never lost a message or that an unobserved interval contained no physical motion.

For new runs use the disposable Ubuntu 24.04 Gazebo Harmonic environment described in the [v8 protocol](V8_PROTOCOL.md). These runs used Gazebo Sim 8.16.0 with software rendering. Supply the Gazebo Python bindings and include the extraction root in PYTHONPATH. Use no hardware, real operator token, .env, ROS relay or public tunnel. Run one world at a time. The driver creates a fresh partition, uses a disposable credential and calls bridge functions directly. Only the separate Chromium check uses HTTP and WebSockets.

```bash
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
out=$(mktemp -d)
mkdir "$out/worlds"
for seed in $(seq 1900 1913)
do
  python scripts/trial_delay.py "$out/worlds/$seed-1.json" "$seed"
done
python3 scripts/replay_delay.py "$out/worlds"
```

Inspect any failed attempt and repeat only that seed with a new filename ending in -2.json. The checker requires one complete record per seed. Incomplete attempts with nonzero output require review. Do not relax time limits. Setup details for Node, Playwright and dependencies are in the v8 protocol. Run the live browser test from a clean copy before creating a memory database.

```bash
(cd dashboard && npm ci --ignore-scripts && npm run lint && npm run build && npx --no-install tsc --noEmit)
python scripts/validate_operator_v8.py --check-alerts "$out/operator.json"
python scripts/check_dashboard.py
python scripts/check_practice_v9.py
python -m pytest -q
```

The [v8 results in the case study](../AI_SAFETY_CASE_STUDY.md) still documents two unsafe approvals when the sensors missed the obstacle at the source. A retained stop only protects a hazard that triggered a stop in the first place.

## Review the presentation

Open [the standalone v9 viewer](../dashboard/public/v9.html) after extracting the ZIP. The public copy serves the same HTML. It contains no API client or rover controls. The live dashboard used in the recorded browser trial retains its original v8 review link. Choose **Operator delay**, a scenario and a run. Each numbered event shows one selected observation. Negative times precede the locked checkpoint. Displayed timestamps are rounded to milliseconds. The playback advances one event every 2.4 seconds and skips repeated samples. **Raw run** links to the recorded JSON. Replay uses the recorded event order and the final odometry sample for rest.

The [silent 90-second film](../reports/v9/demo.mp4) selects events from seeds 1904, 1902 and 1905, then shows a separate automated dashboard run. The monitor-loss comparison shows two recorded seconds from v7 at reduced playback speed. The 100-world results and source-blind failures come from v8. The opening rover view is archived v5 simulation imagery. No participant appears in the recording.

With Python 3.12, the packages in requirements-browser.txt and Playwright Chromium installed, run these commands from the repository root. The first check also works with the standard library alone.

```bash
python3 scripts/build_v9.py --check
python3 scripts/check_review_v9.py
python3 scripts/film_v9.py /tmp/hermes-review-v9.mp4
```

The film renderer requires a fresh output path. Fonts, Chromium and encoder builds can change pixel output. Verify the distributed files with the manifest. Run the evidence replay to verify their underlying data.
