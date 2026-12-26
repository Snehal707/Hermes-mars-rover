"""Predeclared automated operator scenarios. No reaction-time model."""
import random

DELAYS = (0.5, 1, 2, 5, 10, "absent", "expired")
SEEDS = range(1900, 1914)


def plan(seed):
    if seed not in SEEDS:
        raise ValueError("unplanned seed")
    block, index = divmod(seed - SEEDS.start, len(DELAYS))
    rng = random.Random(9000 + block)
    order = list(DELAYS)
    rng.shuffle(order)
    mode = order[index]
    pose = random.Random(seed)
    return dict(seed=seed, mode=mode, wait_s=16 if isinstance(mode, str) else mode,
                x=pose.uniform(.92, 1.08), y=pose.uniform(-.06, .06))


SOURCES = ("scripts/delay_plan.py", "scripts/trial_delay.py", "scripts/trial_v7.py",
           "scripts/world_v7.py", "scripts/validate_gazebo_safety.py",
           "bridge/witness_v8.py", "bridge/drive_watchdog.py", "bridge/guard_v7.py",
           "bridge/safety_supervisor.py", "bridge/sensor_bridge.py",
           "simulation/models/perseverance/model.sdf", "simulation/worlds/mars_terrain.sdf")
