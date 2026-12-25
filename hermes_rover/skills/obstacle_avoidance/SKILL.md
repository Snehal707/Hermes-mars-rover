---
name: obstacle-avoidance
description: Navigate around obstacles detected by LIDAR
version: 1.0.0
tags: [obstacle, navigation, safety, mars]
---

# Obstacle Avoidance Protocol

When an obstacle is detected:

1. **STOP** immediately (drive_rover with linear=0, angular=0)
2. Read sensors and report the obstacle to the operator. Await authorized rearm; do not turn or reverse while latched.
3. After rearm, reassess the path with fresh LIDAR and IMU readings.
4. Only request a new, bounded move if the supervisor permits it. Each subsequent move requires another safety decision.

If the path remains unsafe or unknown, remain stopped and request operator assistance.
