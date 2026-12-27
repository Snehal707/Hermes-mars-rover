"""Film-only configuration. Keep all drive, depth and feedback settings unchanged."""

import argparse
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.world_v13 import config, world

EXTRA = "scripts/studio_v13.py"


def studio(folder, d):
    if not d.get("film"):
        raise ValueError("requires instrumented scene")
    path = world(folder, d)
    scene = ET.parse(path)
    scene.find("world/scene/shadows").text = "false"
    for light in scene.findall("world/light/cast_shadows"):
        light.text = "false"
    scene.write(path)
    sdf = folder / "perseverance/model.sdf"
    model = ET.parse(sdf)
    for name in ("external", "rgb"):
        model.find(f".//sensor[@name='{name}']/update_rate").text = "10"
    model.write(sdf)
    return path


if __name__ == "__main__":
    from trial_v13 import FILES, record, run

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("name")
    args = parser.parse_args()
    settings = dict(config(args.name), studio=True)
    os.environ.update(HERMES_FAN_SEED=str(settings["seed"]), HERMES_FAN_LOSS="0")
    record(args.output, settings, FILES + [EXTRA], studio, run)
