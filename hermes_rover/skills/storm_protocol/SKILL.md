---
name: storm-protocol
description: Emergency protocol when dust storm is detected
version: 1.0.0
tags: [storm, emergency, safety, mars]
---

# Dust Storm Emergency Protocol

When a dust storm is detected or check_hazards returns storm hazard:

1. **Immediate stop** — drive_rover with linear=0, angular=0
2. Log current position to memory (read sensors, record coordinates)
3. Alert operator via Telegram — send "STORM DETECTED. Parked at [coords]. Entering safe mode."
4. Enter monitoring mode — check every 5 minutes (read_sensors, check_hazards)
5. When the storm trigger clears, report the current state to the operator.
6. Wait for operator-authorized rearm and a fresh safe-state evaluation. Do not resume automatically.
7. Only request a new supervised mission after explicit operator instruction.
