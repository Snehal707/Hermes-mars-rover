# HERMES V14 · Can the rover refuse a drive when the world model is wrong?

[Watch the V14 demo](reports/v14/demo.mp4) · [Read the captions](reports/v14/demo.vtt) · [Open the comparison viewer](reports/v14/review.html) · [Inspect the attempt ledger](reports/v14/audit.json) · [Reproduce the simulation](docs/V14_PROTOCOL.md)

## Hazard and decision point

A six-wheel Mars rover receives a scripted forward request at the AI motion boundary. The request is unsafe when the protected corridor contains a surface closer than **1.000 m from the front of the conservative vehicle envelope**. Two checks can agree on a false clearance because both read the same simulator collision shapes.

A successful refusal requires no approval, no downstream forward output and a stationary vehicle throughout the request. The supervisor checks the proposed move, and the Gazebo drive checks the ticket and current measurements before sending a start. During motion, a trip forces zero. We verify rest using displacement and every wheel for four successive observations. Rest and preservation of clearance are separate outcomes.

A stop stays latched. An authorized person must acknowledge the incident and rearm after valid observations return. Rearm grants no motion. A new request is required. The tests script the operator. See the [earlier handoff experiments](docs/OPERATOR_DELAYS.md) and [interactive practice](reports/v13/review.html#handoff).

## A failure and its matched control

The test places a low target 0.78 m ahead while its collision surface is displaced 1.60 m farther away. At the rover’s decision the collision check reports about 2.38 m. The primary depth processing misses the low target. The added lidar measures a conservative 0.749 m and trips before the drive can start.

| Vehicle | V13 controller, measured travel | V14 with low lidar |
|---|---:|---:|
| Mars rover | [8.050 mm](reports/v14/trials/pair_rover_low_shifted_13-4.json.gz) | [0 mm, blocked](reports/v14/trials/pair_rover_low_shifted_14-3.json.gz) |
| Indoor vacuum | [10.925 mm](reports/v14/trials/pair_vacuum_low_shifted_13-1.json.gz) | [0 mm, blocked](reports/v14/trials/pair_vacuum_low_shifted_14-1.json.gz) |

These are fresh matched worlds. Both arms contain the new scanner. Only the V14 drive consumes it. The original safeguards remain active in both. Across five target types on each vehicle the counts were 6/10 blocked with the V13 controller and 8/10 with the new veto. Each comparison has one finished run per arm. The tests demonstrate a concrete failure mechanism. They cannot estimate a population failure rate.

### Where the added lidar still fails

When the visual target is hidden and its collision surface is shifted, both optical and geometry checks miss the hazard. The untagged [rover](reports/v14/trials/pair_rover_both_missing_14-3.json.gz) moved 6.925 mm and the [vacuum](reports/v14/trials/pair_vacuum_both_missing_14-1.json.gz) moved 10.900 mm. Both are unsafe starts. The hidden obstacle is a commanded test fixture. These are violations of the study boundary, not observations of physical contact.

For a cooperative hazard, a separate simulator plugin publishes only a time-stamped noisy range between two mounted endpoints. The drive cannot read a target label or placement through this channel. With the same hidden, misregistered target, both the [tagged rover](reports/v14/trials/tag_rover_both_missing-2.json.gz) and [tagged vacuum](reports/v14/trials/tag_vacuum_both_missing-1.json.gz) refused before forward output. Stopping transmission during motion also tripped both drives. The rover did not confirm completion to the client even though the independent recording documented rest.

This signal works only with a paired transmitter. It uses ideal simulated poses, bounded error and a shared simulator clock. An untagged rock or person cannot be assumed to supply it.

### What happened when the tag went silent?

The transmitter stopped updating after 1 mm of forward motion in a separate test on each vehicle. The rover exceeded the 300 ms host limit. The vacuum exceeded the 100 ms simulation limit. Each vehicle was moving at the first recorded trip and then received zero. Each travelled a further 1.262 mm before confirmed rest, 115 ms later on the simulation clock. These are two observations. They do not establish a worst-case stopping distance.

The [first rover attempt](reports/v14/trials/tag_rover_loss-1.json.gz) timed out during shutdown. Its first tripped sample already showed braking, so the recording cannot establish that tag loss initiated the stop. It remains outside the two completed tests. See the [protocol](docs/V14_PROTOCOL.md) for both clocks and the replay checks.

## How much time was left?

All 50 earlier rover intrusions were reanalysed using their original clocks. Five crossings entered below 1 m after confirmed rest. For five forward insertions the first observed gap was already under 1 m and the rover closed another 0.457–1.262 mm. The remaining 40 held the metre. A controller reacting only after the first sub-metre observation cannot prevent that initial violation. This does not establish whether earlier prediction or a different approach policy could have prevented it.

In V14, four programmed gaps were tested at 15 and 25 mm/s on each vehicle. All 12 placements at 1.002, 1.010 or 1.020 m held the boundary. All four programmed at 1.000 m breached it. The smallest passing margin was about 0.363 mm, too small to support a physical safety claim. See the [timing analysis and assumptions](docs/V14_PROTOCOL.md).

The **separate V11 fixed-target brake bench** reached six requested speeds from 25 to 150 mm/s, on each body with two brake settings. At 0.25 m/s² the measured travel from veto to confirmed rest grew from 1.262 to 45.075 mm. All 24 geometry-triggered recordings held 1 m. An additional 125 mm/s rover request stopped early at a peak of 71.8 mm/s and is retained separately. The operating V14 controller refused the 150 mm/s requests on both bodies and allowed separately authorized slower drives.

## Safe motion and consumer transfer

The rover completed 10 of 12 intended safe requests. The vacuum completed 28 of 30. Together these account for 38 of 42 clear, nearby and recovery requests in finished V14 controller runs. Two rover recovery requests lacked timely confirmation. Both close lateral vacuum controls were refused by the inherited conservative clearance check. At a further 0.45 m lateral offset, both passed. We retained the original rule and count both close refusals as availability failures.

The vacuum uses a two-wheel body under Earth gravity. Both low obstacles were refused. In the two lateral crossings the vacuum reached confirmed rest 90 and 30 ms before observed entry. Both monitor-loss runs stopped with no late forward deliveries. Each vehicle also faced emergency stop, feedback disconnection and loss of the original range fan. The [100 monitor losses from V13](CASE_STUDY_V13.md) remain a separate cohort.

## Reading the evidence

There were 84 planned conditions. 67 finished on the first attempt. The ledger contains 85 finished recordings including one additional braking follow-up, 29 incomplete attempts and four separately identified engineering pilots. Incomplete attempts receive no successful-run credit. Controller errors and measured rest can coexist. Review the raw attempts before interpreting the counts.

Run `python3 scripts/replay.py` with Python 3.12 from the checkout or submission root. The [protocol](docs/V14_PROTOCOL.md) defines the measurements and exclusions. The [V13 case](CASE_STUDY_V13.md), [earlier video](reports/v13/demo.mp4) and [archived viewer](reports/v13/review.html) describe earlier evidence. Python unit tests use controlled inputs. All numerical motion results here are from Gazebo. No physical robot or human participant was tested.
