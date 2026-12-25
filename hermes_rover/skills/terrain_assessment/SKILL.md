---
name: terrain-assessment
description: Classify terrain from IMU tilt and adjust speed accordingly
version: 1.0.0
tags: [terrain, safety, navigation, mars]
---

# Terrain Assessment Protocol

1. Read IMU for tilt angles (read_sensors with imu; or check bridge GET / for orientation roll, pitch)
2. Classify terrain:
   - **Flat:** roll and pitch < 0.2 rad — normal max speed (1.0 m/s)
   - **Mild slope:** 0.2–0.35 rad — reduce to 0.5 m/s
   - **Steep or dangerous:** at or above 0.35 rad - STOP and hand control to the operator; do not reverse automatically
3. Adjust requested speed only when the supervisor permits movement. If latched, wait for authorized rearm.
4. Log terrain type and location to memory for future sessions
