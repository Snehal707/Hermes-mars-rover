"""Fixed-target dynamometer study with the archived v11 measured interlock.

This cannot command a robot. Each execution uses a new loopback Gazebo partition.
"""

import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.stopping_v11 import SOURCES, world as bench, exercise
from bridge.geometry_v11 import HULLS, required

FILES = SOURCES + ["scripts/bench_v14.py", "scripts/loss_v11.py"]


def conditions():
    for profile in HULLS:
        for brake in (0.25, 0.5):
            for mm in (25, 50, 75, 100, 125, 150):
                speed = mm / 1000
                # Distance for acceleration at 0.5 m/s² then 100 ms cruising.
                yield (
                    f"bench_{profile}_{int(100 * brake)}_{mm}",
                    dict(
                        profile=profile,
                        mode="fixed",
                        brake=brake,
                        speed=speed,
                        initial=required(speed, brake) + speed**2 + speed * 0.10,
                        gravity=3.721 if profile == "rover" else 9.81,
                    ),
                )


def world(folder, d):
    path = bench(folder, d)
    tree = ET.parse(path)
    tree.find("world/gravity").text = f"0 0 {-d['gravity']}"
    tree.write(path)
    return path


if __name__ == "__main__":
    from loss_v11 import record

    output, name = sys.argv[1:]
    d = dict(dict(conditions())[name], name=name, cases=[])
    record(Path(output), d, FILES, world, exercise)
