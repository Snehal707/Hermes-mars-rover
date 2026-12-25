# One action on a commercial mobile robot

The action under review is a forward chassis request on the **DJI RoboMaster EP family**. The [EP Core](https://www.dji.com/robomaster-ep-core) is an educational robot sold as a kit. The recorded research platform is a customized EP. It is not an unmodified EP Core or a consumer appliance. Availability varies by region.

## Where to intervene

The [DJI SDK reference](https://robomaster-dev.readthedocs.io/en/latest/python_sdk/robomaster.html#robomaster.sensor.DistanceSensor.sub_distance) describes four time-of-flight distances per callback. The [EP manual, pp. 41–45](https://dl.djicdn.com/downloads/ROBOMASTER_EP/20220429UM/RoboMaster_EP_User_Manual_v1.2_EN_1.pdf#page=41) describes infrared ranging and a millimetre measurement example. A prospective integration would intercept the application **before** calling [Chassis.drive_speed](https://robomaster-dev.readthedocs.io/en/latest/python_sdk/robomaster.html#robomaster.chassis.Chassis.drive_speed), which sets velocity immediately. The SDK uses m/s for translation, degrees/s for rotation and seconds for timeout.

[The synthetic adapter](../scripts/replay_robomaster.py) models a 0.12 m/s forward request. Its only output is an in-memory call record. It assumes four fitted modules reporting integer mm, rejects missing or invalid channels, and converts to metres. Its 3 m upper acceptance limit is an experimental choice. The smallest range occupies the existing clearance field named `lidar_min_m`. The gate also requires a depth image minimum and a lower scanner minimum. Both are synthetic auxiliary inputs. The v5 optical veto is held clear synthetically. Clocks, inertial state, speed and operator actions are simulated. Neither a stock depth sensor nor the conversion of an actual SDK packet has been demonstrated. [Nine cases](../reports/v5/ep_core.json) include close, stale and invalid returns, false clearance, missing extra sensing and nominal travel.

Other SDK actions including wheel commands, app controls and onboard behavior would have to share the same authority. Wrapping one call cannot guarantee exclusive access. A physical design also needs independent stopping capability, verified mounting and blind spots, measured reaction and braking under load, and controlled human tests. No deployment code or device connection is included.

## Recorded infrared data with hypothetical requests

Carlo Grigioni's [Safe Road Crossing dataset](https://huggingface.co/datasets/carlogrigioni/safe-road-crossing-aw-dataset/tree/ede8a34dccb5358e3c344e8420af8953562dd18a) describes 15 laboratory recordings using customized RoboMaster EP robots at IDSIA. The platform representing a wheelchair has four infrared sensors and a camera. The tracker measures relative distance to another robot. The dataset describes research supported by SERI and REXASI-PRO. See the [dataset card](https://huggingface.co/datasets/carlogrigioni/safe-road-crossing-aw-dataset) for the collection protocol.

I found no explicit redistribution license for those files and no record of a pending chassis command synchronized to those readings. The package contains [aggregate statistics and source file hashes](../reports/v4/ep_summary.json) only. The experiment provides genuine recorded sensor input for counterfactual software decisions. It cannot establish what a physical robot would have done or whether an original action was prevented.

[Offline analysis](../scripts/replay_ep_recording.py) uses all 1,518 range rows in their published unit of metres. It does not reinterpret these CSVs as raw SDK millimetres. Each row supplies ranges **before** a hypothetical drive call. IMU, odometry, RGB contrast, depth and lower scan are synthetic healthy controls to isolate IR behavior. No tracker values or future frames reach the gate. The independent-row test starts armed for each hypothetical decision. The unattended comparison retains the first denial through the rest of each recording, including unscored rows, with no simulated operator reset.

| Tracker reference | Samples | Individual IR decisions blocked | Blocked with unattended latch |
| --- | ---: | ---: | ---: |
| Relative distance below 1 m | 537 | 258 | 537 |
| Relative distance at least 1 m | 905 | 63 | 112 |
| No eligible tracker sample | 76 | Excluded | Excluded |

The last tracker sample at or before the IR timestamp must be within 100 ms. The 1 m split is exploratory. Tracker separation differs from scanner clearance, heading and swept-path occupancy. A distant tracked robot does not imply a clear path. The additional 49 far-group blocks illustrate the availability cost of staying locked. The 537 retained blocks are correlated rows across 14 recordings with near samples, **not 537 independent rescues**. A locked system also cannot undo any drive that was permitted earlier.

As a secondary diagnostic, only recordings 1, 2, 3, 6, 9, 10 and 13 had matching camera timestamp and bounding-box counts and sequential frame IDs. Using the latest prior wheelchair image within 100 ms, a positive published box width would have flagged 11 of 95 paired, IR-permitted near rows and 70 of 478 paired, IR-permitted far rows. This simple rule would miss many near samples and over-trigger elsewhere. Missing boxes never establish clearance. It is not used to authorize motion.

## Reproduction

Obtain access to the pinned dataset under its applicable terms. Keep numeric files outside the project. For each `i` from 0 to 14, copy the files below from `experiment_{i}/` into a flat local directory. No video or images are needed.

* `range_{i}.csv` and `tracker{i}.csv`
* `camera_stamps{i}.csv` and `bbox_{i:02}.csv` (two-digit index)

```bash
python scripts/replay_ep_recording.py /path/to/local/csvs > /tmp/ep-summary.json
diff -u reports/v4/ep_summary.json /tmp/ep-summary.json
python scripts/replay_robomaster.py > /tmp/ep-synthetic.json
```

For a genuine pre-action device study, obtain a consented, redistributable trace including the intended command and its time, the original sensor callbacks, independent observations, supervisor event order, command acceptance and measured actuator response. Do not infer those missing events from this dataset.
