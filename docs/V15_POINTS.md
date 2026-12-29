# Detecting an untagged obstacle after its surface disappears

The Mars rover receives a 25 mm/s request for 0.6 seconds. A box is 0.78 m ahead, inside the one-metre safety boundary. Its visual surface has been removed, its collision shape is displaced 3.2 m behind a reference wall and it has no passive reflector. The indoor vacuum repeats the same fault. Both are private Gazebo simulations. The earlier [gate experiment](V15_CELL.md) required controlled entry. This series uses no gate or transmitter on the obstacle.

## What information remains?

The box still has a simulated body. The [instrument](../scripts/points_v15.py) reads canonical link poses from a fixed list of single-link world models. It projects elevated centres into the forward lane, accounts for vehicle width and rounds the closest longitudinal distance down to 1 cm. The test box's centre is 9 cm behind its front face. The drive receives a timestamp and one integer bin. It gets no object name, placement command or fault setting from the instrument.

The [additional veto](../bridge/scatter_v15.py) subtracts 0.25 m to cover the tested footprint radius. It checks the remaining distance against the 1 m boundary, a 1 cm margin, another centimetre for quantization and a speed-dependent reserve. A missing, stale or invalid measurement cannot grant motion. The inherited checks stay active. This controller runs only in an isolated Gazebo transport partition.

**Privileged simulator data remains essential.** The point signal is independent of the visual surface, collision offset and passive reflector list. It still depends on Gazebo body poses. Large bodies, offset origins, multi-link objects, unlisted objects or shared pose errors can defeat it. Counting elevated points may cause unnecessary stops under overhangs. The model omits occlusion and sensor noise. This is a simulation sensitivity study. Real radar accuracy and hardware independence remain untested.

## Matched trials

[Point recordings](../reports/v15/scatter) · [Reference recordings](../reports/v15/reference) · [All new attempts](../reports/v15/probe.json)

The first instrument ran four trials per condition on each vehicle. It blocked eight requests with the visual surface removed. When the instrument suppressed all points closer than 1.5 m, eight unsafe starts followed and forward travel ranged from 5.225 to 10.100 mm.

The [reference test](../scripts/reference_v15.py) injects a simulated 0.75 m return through the same projection function on a separate input. A failed reference converts the scene reading to an invalid bin. The test apparatus sets the fault after the clear drive and before placement. After a refusal it removes the hazard, then restores the receiver before rearm. A separate diagnostic stream records the raw signal, reference, test setting and output. Replay matches them to drive receipts by acquisition timestamp.

| Reference experiment | Unsafe starts | Forward travel | Recovery drives completed |
|---|---:|---:|---:|
| Receiver working, target present | 0/6 | 0 mm | 6/6 |
| Receiver suppresses nearby returns including the reference | 0/6 | 0 mm | 6/6 |
| Input suppresses nearby targets before the reference is injected | 6/6 | 5.675–9.750 mm | No lockout |

The 18 reference trials used three repeats per vehicle and condition. The six internal receiver faults produced a scene reading near 3.49 m and a failed reference. The drive refused them 0.844–1.971 ms after the request. Across the two point studies all 34 initial controls completed. All 20 refusals preceded nonzero output, and all 20 recovery drives completed after premature rearm was denied and the hazard removed. The eight original misses and six upstream misses are separate failures.

The decision times start when the drive request arrives. The obstacle was already placed and sampled. The times exclude detection delay, braking and human response. A receiver fault can also prevent a safe drive. The reference covers only a fault shared by its injected pulse. It cannot diagnose a target missing upstream.

## Recovery under load

[CPU scheduling recordings](../reports/v15/affinity) · [Default comparison](../reports/v15/default) · [Scheduling setup](../scripts/affinity_v15.py)

Each scheduling setting ran six attempts with the 20 Hz mast, two CPU workers and six requested renderer threads. In the shared setting the launcher and workers could run on all eight logical CPUs. In the split setting the workers used CPUs 4 and 6, while the launcher used the remaining six. The masks describe the launcher and worker threads. They do not prove physical CPU isolation or descendant scheduling. A separate six-attempt follow-up used the 10 Hz default and shared CPUs.

| Mast and CPU setting | Attempts | Qualified | Confirmed recovery among qualified | Receipt age at final event for successful recoveries |
|---|---:|---:|---:|---:|
| 20 Hz shared | 6 | 5 | 5/5 | 3.674–11.159 ms |
| 20 Hz split | 6 | 5 | 5/5 | 0.746–5.336 ms |
| 10 Hz shared | 6 | 6 | 6/6 | 1.225–4.991 ms |

The shared 20 Hz setting lost its sixth clear control. At lockout, the latest receipt was running and 150.513 ms old, beyond the 150 ms freshness limit. The split setting lost its fifth clear control with a 93.526 ms old receipt showing braking and a server trip. Neither attempt reached the hazard request. The [earlier 20 Hz failure](V15_CELL.md) occurred during recovery. A final log timestamp includes time spent stopping. The [replay](../scripts/replay_probe_v15.py) checks the receipt at the earlier lockout event and keeps the two ages separate. Later rest cannot retroactively confirm a drive.

These short series cannot establish general failure rates. The scheduling comparison had no difference in qualified counts. We kept the 10 Hz default and the original safety deadlines.

## What happened in the 18 unfinished conditions?

[216 original recordings](../reports/v15/shortfall/runs) · [Per-attempt findings](../reports/v15/shortfall.json) · [Changed setups](V15_FOLLOWUP.md)

Each condition exhausted 12 attempts. Ten of the 216 launches had original completion credit. Of the 206 excluded attempts, 121 retained v14 hazard sequences that passed the stream checks. These 121 included **32 unsafe starts**. All 22 untagged dual-miss sequences started. The older controller also started in ten low-obstacle sequences. These selected traces cannot estimate a failure rate for the full campaign.

Two further streams failed verification. [One](../reports/v15/shortfall/runs/v14/full/pair_rover_both_missing_13/2/trace.json.gz) contained a forward command about 52 ms after the hazard request, stopped on stale feedback and lacked the required recovery request. [Another](../reports/v15/shortfall/runs/v14/full/tag_rover_both_missing/11/trace.json.gz) lacked sustained rest. Neither is included in the 121. The other 83 exclusions comprised 12 partial tag-loss streams, 34 v11 partial streams, 24 missing-geometry lockouts, 10 IMU tests followed by depth rearm denials, one failed clear control and two inconclusive cases.

No extra completion credit was awarded. The original coverage remains at 934 of 952 conditions with three verified recordings. The 18 revised setups and the two-thread renderer shortfall have separate denominators. The unified review discloses the missing recordings separately.

## Evidence provenance and reproduction

An interrupted development session lost its temporary experiment files on a WSL restart. The new studies were reconstructed and rerun in persistent storage. This package counts only the retained reruns. No measurement from the lost runs was copied into the results. The 216 historical files were recovered byte for byte from the existing evidence ZIP and checked against the original hashes.

Extract the submission package and run the full verification from its root with Python 3.12 on Linux.

```sh
python3 -S scripts/verify_v15.py
```

For a narrower check use `python3 -S scripts/replay_probe_v15.py --check` or `python3 -S scripts/shortfall_v15.py --check`. The latter reads the 216 historical files, checks their hashes and scenario identity, and compares source digests to the recorded configurations. The other historical repeats use the compact ledger. The complete historical archive is separate.

To collect fresh observations use the [isolated Gazebo setup](V15_PROTOCOL.md), a clean tree, six requested renderer threads, an eight-logical-CPU host for scheduling and a fresh private directory. Run one series at a time. The order reverses after each round. The collector preserves existing attempts on restart.

```sh
python3 scripts/run_probe_v15.py "$EXTRA" affinity
python3 scripts/run_probe_v15.py "$EXTRA" scatter
python3 scripts/run_probe_v15.py "$EXTRA" reference
python3 scripts/run_probe_v15.py "$EXTRA" default
python3 -S scripts/replay_probe_v15.py --folder "$EXTRA"
```
