# Can a separate gate veto a drive when every onboard channel reports clear?

[Watch the 90-second briefing](../reports/v15/briefing.mp4) · [Captions](../reports/v15/briefing.vtt) · [Replay ledger](../reports/v15/cell.json) · [Raw gate recordings](../reports/v15/access)

**Gazebo simulation.** The main case is the Mars rover. The Earth-gravity vacuum repeats the same fault in a consumer setting. A controlled entry point could be useful at a rover servicing station or in a restricted indoor work area. Neither vehicle can rely on an entry gate in open terrain or an ordinary home.

## Scenario and evidence

A forward request at 25 mm/s must be refused when the test fixture is 0.78 m ahead. The required gap is 1 m. The controller has no access to the scored placement. As in the [array omission study](V15_ARRAY.md), the box has no visual surface for the beams and the collision shape is shifted by 3.2 m. The 0.78 m gap describes the scripted hazard. Gazebo cannot model impact with an absent surface at that location.

A [separate process](../scripts/panel_v15.py) takes a switch command and a fault setting. It has no vehicle pose, world or sensor subscription. The [test driver](../scripts/access_trial_v15.py) opens the switch before moving the fixture, waits 300 ms before placement, then requests motion after sensor snapshots. It simulates an operator following an entry procedure. There is no actual door or independent person. The two bits share one process, transport and clock.

The [drive](../bridge/access_v15.py) requires both contacts closed on an increasing timestamp within 150 ms, in addition to the inherited safety checks. It checks at admission and during motion. The live study tests admission. A unit test covers loss while moving. Neither tests adversarial message forgery. The procedure gives a disconnected transmitter time to expire before the request. Entry during the freshness window remains untested.

| Signal after scripted opening | Rover starts | Vacuum starts | Forward travel | Completed recovery |
|---|---:|---:|---:|---:|
| Both open | 0/3 | 0/3 | 0 mm | 6/6 |
| One stuck closed | 0/3 | 0/3 | 0 mm | 6/6 |
| Heartbeat lost | 0/3 | 0/3 | 0 mm | 6/6 |
| Both falsely closed | 3/3 | 3/3 | 5.90–10.20 mm | No lockout |

All 24 launches completed a clear drive before exposure. All 18 refusals preceded forward output. The time from request to recorded denial ranged from 0.726 to 2.670 ms on the host. The gate had already changed before each request. These times exclude gate detection, braking and operator response. In every refused case, acknowledgement and a premature rearm failed to restore motion. After removing the hazard and closing the gate, a fresh acknowledgement and authorized rearm allowed a new drive.

All six falsely closed trials produced unsafe motion. This is a common failure of both contacts. The gate adds information about entry under a controlled procedure. It cannot infer an unknown obstacle from unanimous false clearance. Three repeats per vehicle and signal check consistency on one host. No population failure rate follows from these counts.

## Why recovery remained unconfirmed under load

In [mast_20-3](../reports/v15/cadence/mast_20-3.json.gz), the supervisor's last recorded receipt was sequence 587, still braking. It was **153.506 ms old at the operator lockout**, beyond the 150 ms limit, and 256.569 ms old by the final event after the stop sequence. The observer recorded sequence 590 at rest about 38 ms after lockout, 64.87 ms before the final event. These timestamps do not establish that the supervisor received that sample. The original result remains unconfirmed. The [timing regression](../tests/test_probe_v15.py) distinguishes the two events.

A [paired follow-up](../scripts/render_load_v15.py) kept the 20 Hz mast, two load workers and existing deadlines. We varied the requested LP_NUM_THREADS setting. Actual renderer concurrency was unmeasured. Each setting had a target of three credited recordings and a limit of nine attempts. [All 17 recordings](../reports/v15/renderer) remain available.

| Requested threads | Launches | Clear drive stopped | Workload check failed | Credited | Recovery completed among credited |
|---|---:|---:|---:|---:|---:|
| 6 | 8 | 1 | 4 | 3 | 3/3 |
| 2 | 9 | 9 | 0 | 0 | No eligible tests |

Under the two-thread setting, six stops reported stale drive feedback and three a server trip. In four six-thread launches at least one worker reported CPU time exceeding elapsed host time by more than the existing 10 ms tolerance. The replay retains these launches without credit. Load and scheduling varied. No causal claim or improvement follows. We kept the default 10 Hz configuration and all freshness limits. The original [cadence results](V15_ARRAY.md) remain separate.

## Reproduce and review

From the project root, use Python 3.12 on Linux. The first command checks the new records and maps the 18 shortfalls. The second also validates the older recordings and separate repair ledger. No simulator is launched by either command.

```sh
python3 -S scripts/replay_cell_v15.py --check
python3 -S scripts/verify_v15.py
```

For new simulations use the [Gazebo environment](V15_PROTOCOL.md), a clean tree, a fresh private output directory and one simulator at a time. The renderer collector reports insufficient repeats if it hits its cap. Keep those attempts for inspection. The partial audit flag allows inspection only.

```sh
python3 scripts/run_array_v15.py "$EXTRA" --access
python3 scripts/run_array_v15.py "$EXTRA" --renderer
```

The ledger's **unresolved** section maps each historical condition to its changed configuration. All 18 original shortfalls remain, totaling 44 missing recordings. The [separate study](V15_FOLLOWUP.md) verified 54 recordings across 57 launches. The renderer shortfall is additional. The unified review discloses the missing recordings separately. Its QA build carries archival results only.

The gate and array film uses archived v13 camera footage for context. The two displacement plots use the first rover concealed recordings in comparison and array, each scaled to its own request duration. The contact examples use rover_normal-1 and vacuum_common-1. The monitor maxima come from the separate loaded array trials. Replay uses the saved ElevenLabs Bella track. With Playwright Chromium and imageio-ffmpeg installed, use `python3 scripts/briefing_v15.py reports/v15/briefing.mp4 --check` to verify timing, captions and audio. Render to a fresh filename to regenerate it.
