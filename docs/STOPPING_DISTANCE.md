# Separating software stops from physical braking

**No physical braking distance has been measured.** The six observations below come from two disposable Gazebo Harmonic worlds. They establish simulator behavior for this controller and terrain. They provide no safe speed or clearance for a physical robot.

## What moved after the stop request?

The [measurement harness](../scripts/validate_stopping.py) made three straight drives in each world. Each began with authenticated acknowledgement and rearm. A subscriber tracked the simulated model on `/world/mars_surface/dynamic_pose/info`, independently of the wheel encoder estimates used for rearm. A second subscriber logged velocity commands. Neither observer provides safety inputs.

| Gazebo world | Requested speed | Measured approach | Request to rest | Request marker pose age |
| --- | ---: | ---: | ---: | ---: |
| [1](../reports/v5/stopping1.json) | 0.10 m/s | 0.100 m/s | 1.93 cm | 3.3 ms |
| 1 | 0.15 m/s | 0.131 m/s | 3.76 cm | 8.9 ms |
| 1 | 0.25 m/s | 0.219 m/s | 8.51 cm | 4.6 ms |
| [2](../reports/v5/stopping2.json) | 0.10 m/s | 0.100 m/s | 1.52 cm | 2.1 ms |
| 2 | 0.15 m/s | 0.133 m/s | 3.55 cm | 20.4 ms |
| 2 | 0.25 m/s | 0.218 m/s | 6.44 cm | 17.4 ms |

The test calls the software stop once three successive measured intervals reach 85% of the requested speed. Some drives were still accelerating. The position trace starts before the request. The analysis sums planar travel from the last pose **received before** the client calls stop, through the last interval above 0.01 m/s. It requires at least 0.30 s of subsequent simulated rest. Sample times use the Gazebo clock. Host receipt times identify the start sample. The two clock origins are never subtracted from one another.

This is an estimate with transport and scheduling error. The request marker ages in the table use host time and exclude transport delay before receipt. The extra zero-to-rest diagnostic uses the first observed zero command. That observation had a 254 ms old pose in world 2 at the highest speed. Do not interpret that diagnostic as precise brake onset. Differences across worlds illustrate why these samples cannot establish a worst case.

The [Gazebo DiffDrive documentation](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1DiffDrive.html) describes the simulated velocity controller. The [model](../simulation/models/perseverance/model.sdf) sets the linear acceleration limits to ±0.5 m/s². The [Mars world](../simulation/worlds/mars_terrain.sdf) uses simulated gravity and contact physics. Hardware inertia, load, wheel slip, actuator delay, battery condition and floor friction remain unmeasured.

## What would count as physical evidence?

An independent hardware team would need a controlled, instrumented test with a protected test area and independent emergency cutoff. Required evidence includes the robot and firmware identification, rig calibration, measured load, surface conditions, synchronized software request and actual braking onset, independent position and velocity measurements, tracking uncertainty, repeated conditions and retained failures. Do not connect this simulation stack to a physical actuator.

The [offline analyzer](../scripts/analyze_stop_trace.py) can review an existing straight-line recording without controlling a robot. It expects CSV columns `time_s,position_m,velocity_mps,event` with finite measurements on a single clock at intervals of 50 ms or less. Use independently measured position projected along the direction of travel, signed speed and exactly one `request` followed by a separate measured `brake` marker. Leave other event cells empty. A published zero alone cannot supply the brake marker.

```bash
python scripts/analyze_stop_trace.py /path/to/independent-recording.csv
```

The tool reports maximum forward excursion from each marker. It requires 0.5 s of final speeds at or below 0.01 m/s and no more than 5 mm of position drift during that interval. These are analysis settings. Results stay labelled unverified regardless of input filename. The tool cannot authenticate provenance, correct poor calibration or certify a safe stopping envelope. Its [tests](../tests/test_stop_analysis.py) use synthetic numbers exclusively.
