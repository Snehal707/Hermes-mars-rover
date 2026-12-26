# What happens if the process that sends stop dies?

The main campaign tested a stalled **caller** with a working monitor. This separate experiment kills the **monitor** after Gazebo reports forward motion. A locked bridge still has to get a stop to the wheels. These six runs use one clear scene and three injection delays. They are excluded from the randomized campaign, viewer and film.

## Observed results

Each server received a 350 ms control request at 0.12 m/s, then a fresh two-second request. All six controls showed forward commands, positive simulated wheel speed, zero commands and return to rest before the next request. The test driver waited for odometry above 0.05 m/s and applied the listed extra host delay before terminating its own monitor. Both profiles retained the operator lock and reported three failed attempts to send zero through the dead monitor.

| Delay | Stock drive at last sample | Watchdog first zero | Watchdog first rest | Watchdog at last sample |
|---:|---:|---:|---:|---:|
| 0 ms | [0.120 m/s](../reports/v7/loss/stock-0.json) | 103.431 ms | 610.688 ms | [0 m/s](../reports/v7/loss/leased-0.json) |
| 30 ms | [0.120 m/s](../reports/v7/loss/stock-30.json) | 88.784 ms | 742.224 ms | [0 m/s](../reports/v7/loss/leased-30.json) |
| 65 ms | [0.120 m/s](../reports/v7/loss/stock-65.json) | 132.863 ms | 804.317 ms | [0 m/s](../reports/v7/loss/leased-65.json) |

Times start immediately before the kill call. A separate subscriber timestamps the first zero delivered on the drive input topic. Rest is the first subsequent odometry reading with absolute forward speed at most 0.001 m/s. Later samples stayed below that threshold. The last sample is at least two host seconds after injection. The stock runs had no downstream zero during observation. Each server was torn down at the end of its test. The measurements describe host time under software rendering, with no guarantee of real-time simulation, chassis rest or physical braking.

## What changes in the experiment

The [test driver](../scripts/monitor_loss.py) builds a private v7 rover with the original supervisor, scanner, operator acknowledgement and rearm. Only the protected profile inserts a [Gazebo Python system](../bridge/drive_watchdog.py) between the monitor and DiffDrive. The system runs inside the simulator, receives commands on `/v7/drive` and forwards bounded straight motion to `/v7/leased_drive`. A startup zero must precede motion. The host monotonic lease is 150 ms from the most recent accepted forward message. The time remaining at injection depends on the last renewal.

The system checks expiry both on receipt and before simulation updates. Late renewals cannot clear a trip. Invalid motion, reset, failed publication or expiry latches the system for that world's lifetime. While tripped, it sends zero repeatedly on simulation updates. A fresh world and normal operator recovery are required to drive again. The trial leaves the original v7 launcher and recordings unchanged.

The experiment assumes a running Gazebo server, active updates and working delivery to the drive. It cannot guarantee timely stops under host failure, plugin failure, queued or lost messages, or competing publishers. A delayed command can arrive with no indication of its original age. The plugin adds a transport hop. Its effect across the full randomized campaign remains unmeasured. It does not address undetectable perception faults.

## Verify and reproduce

Run `python3 scripts/replay.py --json` for the separate `monitor_loss` results. Replay regenerates the two SDF profiles, verifies source and model hashes, checks event order and controller authority, compares observed commands and recomputes timing from samples. It cannot rerun the scheduler. Each JSON stores host monotonic seconds, with command rows [time, linear m/s, yaw rad/s] and odometry rows [time, x m, forward m/s]. For stock runs the monitor and drive share a topic and one observer. Protected runs have two subscriptions.

For a live rerun follow the [v7 setup](V7_PROTOCOL.md) and include the Gazebo Sim 8 Python bindings, SDFormat 14 Python bindings and [Python system loader](https://github.com/gazebosim/gz-sim/blob/gz-sim8/src/systems/python_system_loader/PythonSystemLoader.cc). The recorded experiment used Gazebo Sim 8.16.0. Use a disposable, credential-free copy with no attached hardware or relays. The stock comparison intentionally leaves the simulated controller without a working stop sender until teardown.

```bash
set -e
out=$(mktemp -d)
python -c 'import gz.sim8, gz.transport13, sdformat14'
for ms in 0 30 65
do
  python scripts/monitor_loss.py "$out/stock-$ms.json" "$ms"
  python scripts/monitor_loss.py "$out/leased-$ms.json" "$ms" --protected
done
echo "$out"
```

The driver refuses to overwrite prior traces. Development checks are excluded. One pilot with a fixed delay stopped before fault injection because simulated wheel speed had not reached the threshold. The recorded protocol waits for actual simulated motion first. If a condition fails, retain the incomplete trace and investigate. The [unit tests](../tests/test_drive_watchdog.py) cover lease transitions and corrupted evidence separately from Gazebo.
