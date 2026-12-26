# Reproducing HERMES v8

## Recorded evidence

Use a fresh extraction and Python 3.12. The review is offline. The standard library checker needs temporary disk space to regenerate model files.

```bash
python3 scripts/replay.py
python3 scripts/replay.py --json
python3 scripts/build_v8.py --check
python3 scripts/package_submission.py
```

The first command verifies the allowlisted file manifest and the v6, v7 and v8 results. It checks source hashes, event order and rearm authority, matches observed command streams, reconstructs seeded simulator inputs, and recomputes the [audit](../reports/v8/audit.json). The [v8 checker](../scripts/replay_v8.py) recalculates the perception decision from normalized samples, the fifth scan and the second subscriber receipt. Monitor-loss trials use event and odometry checks. Replay cannot reconstruct unrecorded sensor frames, attest authorship or reproduce scheduler timing. `--strict` returns 2 on the retained safety failures. A mismatched artifact or invalid sequence raises a verification error.

Open [the read-only viewer](../dashboard/public/v8.html) locally. It is self-contained. Copy this single file as index.html to serve just the review. The page makes no API calls. The 90-second silent film shows recorded evidence, with the comparison plot slowed down, dashboard stills from the live automated test and an archived rover still. The viewer's paired plots are from the [earlier controlled comparison](MONITOR_LOSS.md). The table is from the new 100-world campaign.

## Live Gazebo

Use disposable Ubuntu 24.04 environments with no .env, existing memory database, physical devices, ROS relays, public tunnels or real credentials. Follow [the v7 runtime instructions](V7_PROTOCOL.md) and [the Gazebo system loader setup](MONITOR_LOSS.md). The runs used WSL, Python 3.12, Gazebo Sim 8.16.0, Transport 13, Messages 10, SDFormat 14 and software rendering. The Python loader in the server must see the system bindings and project root. See [Gazebo Harmonic installation](https://gazebosim.org/docs/harmonic/install_ubuntu/) and [Python transport](https://gazebosim.org/api/transport/13/python.html).

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python -m pip install -r requirements-browser.txt
export LIBGL_ALWAYS_SOFTWARE=1 GZ_IP=127.0.0.1
python -c 'import gz.sim8, gz.transport13, sdformat14'
out=$(mktemp -d)
python scripts/campaign_v8.py "$out/worlds"
mkdir "$out/perception"
for mode in original level raised substitute hidden
do
  python scripts/perception_v8.py "$out/perception/$mode-1.json" "$mode"
done
```

The default is one simulator at a time. The recorded campaign also used `--jobs 2` with independent partitions. Each seed starts a new server. After an interruption inspect each incomplete trace and rerun the same command. The runner skips completed seeds and numbers subsequent attempts. Invalid or empty files require inspection. No timeout should be relaxed to complete a trial. The four incomplete attempts at seeds 1040, 1042, 1043 and 1072 exceeded the 700 ms acquisition check before the clear control. Extra concurrent simulator or build load was present. The recordings show only startup zeros. Two setup pilots using seeds 1000 and 1001 are excluded.

The [plan](../scripts/world_v8.py) assigns four requested speeds, two friction settings and a seeded light intensity, fixture x/y and extra kill delay from 0 to 99 ms. Ground μ and μ2 are SDF inputs, 52 runs at 0.25 and 48 at 0.8. The simulator may not apply these parameters identically across engines. There is one flat scene. No physical traction or change in surface material was measured. The command duration is 350 ms for the control and two seconds for the fault trial. The [driver](../scripts/trial_v8.py) intentionally terminates its own monitor after observed speed exceeds 0.05 m/s. The driver observes for at least two host seconds afterwards and tears down the world. Command rows are [host seconds, m/s, yaw rad/s]. Odometry rows are [host seconds, x metres, forward m/s]. The output topic is the DiffDrive input. The independent observer timestamps message delivery, not actuator acknowledgement.

The perception profiles each start one server. The original and level profiles were run before the raised profile was added. The [historical driver](../reports/v8/sources/perception_v8.py.txt) is retained for source verification. All three use the same near placements derived from v7 seeds 820–829 followed by five closer placements. The closest targets are visual fixtures without physical contact geometry. The substitution profile replaces four bridge inputs with held-out clear observations while the proximity scanner is blinded. The source-blind profile sets visibility flags to zero for the visual itself. The subscriber compares minimum distance at a common mast timestamp and checks its most recent receipt. It does not authenticate the publisher or validate the entire payload.

## Operator and offline checks

Use another fresh extraction for the live operator check, before a database has been created. Use Node 22 and the same Python runtime. The browser automation uses a disposable token which is never written into the recordings.

```bash
python -m playwright install chromium
(cd dashboard && npm ci --ignore-scripts && npm run lint && npm run build && npx --no-install tsc --noEmit)
out=$(mktemp -d)
python scripts/validate_operator_v8.py "$out/operator.json"
python scripts/check_dashboard.py
python scripts/check_review_v8.py
python scripts/check_practice_v8.py
python scripts/film_v8.py "$out/demo.mp4"
python -m pytest -q
```

The live automated check starts the loopback services and verifies a preview, subscriber agreement, wrong credential, acknowledgement, separate rearm, new preset and stop. For an interactive bridge, start `python scripts/serve_v8.py` in a fresh copy and follow the API and dashboard steps in the [manual protocol](OPERATOR_TRIAL.md). It starts its own world. It retains the original mounting and includes the receipt check and server watchdog. A watchdog trip requires a new world and operator recovery. The preview is downsampled for inspection and displays age at the bridge. It is separate from the camera safety check.

The dashboard groups the four distance channels at a shared 1 m limit and marks stale or contradictory receipts. The interface review compared public product pages for [Foxglove](https://foxglove.dev/visualization), [NASA Open MCT](https://nasa.github.io/openmct/) and [Grafana](https://grafana.com/oss/grafana/) with the local panel. The changes focus on time alignment, readable numerical columns and visible faults. No comparative usability or accessibility certification is implied. [Practice](operator-practice.html) runs entirely offline. Its automated checks test the mock workflow only. No human outcome is included.

## Version boundaries

The v7 and v6 operator sources that changed are archived by digest. Historical v7 records still use their original sensor gate. The 100 worlds use that gate with a server watchdog. The perception and operator tests add the receipt check. The live dashboard, CLI replay and static viewer have different responsibilities. The viewer has no motion controls. Keep the private bridge, raw working tree and any credential files off a public host.
