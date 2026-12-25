---
name: cliff-protocol
description: Emergency protocol when cliff or drop-off is detected
version: 1.0.0
tags: [cliff, emergency, safety, mars]
---

# Cliff Emergency Protocol

When LIDAR indicates cliff or sudden drop-off ahead:

1. **Emergency stop** — drive_rover with linear=0, angular=0
2. Mark cliff location in memory with coordinates only if odometry is valid.
3. Notify the operator and await explicit authorized rearm. Do not reverse or turn while latched.
4. After rearm, reassess clearance and terrain using fresh sensors. Proceed only if a new supervised movement request is permitted.
5. Avoid this area in future sessions and log the hazard location to memory.
