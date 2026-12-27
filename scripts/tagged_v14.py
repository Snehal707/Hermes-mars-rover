"""Matched cooperative extension with instrumented test fixtures only."""

import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import world_v14

SOURCES = world_v14.SOURCES + [
    "scripts/tagged_v14.py",
    "scripts/transmitter_v14.py",
    "scripts/tag_loss_v14.py",
    "bridge/tag_v14.py",
]


def scenarios():
    pairs = dict(world_v14.scenarios())
    for profile in ("rover", "vacuum"):
        for case in ("both_missing", "loss"):
            d = pairs[f"pair_{profile}_both_missing_14"].copy()
            if case == "loss":
                d.update(mode="nominal", kind="loss")
            yield f"tag_{profile}_{case}", d


def world(folder, d):
    path = world_v14.world(folder, d)
    sdf = folder / "perseverance/model.sdf"
    model = ET.parse(sdf)
    model.find(".//module_name").text = "bridge.tag_v14"
    model.write(sdf)
    tree = ET.parse(path)
    fixture = tree.find("world/model[@name='test_fixture']")
    plugin = ET.SubElement(
        fixture,
        "plugin",
        filename="gz-sim-python-system-loader-system",
        name="gz::sim::systems::PythonSystemLoader",
    )
    ET.SubElement(plugin, "module_name").text = (
        "scripts.tag_loss_v14" if d["kind"] == "loss" else "scripts.transmitter_v14"
    )
    tree.write(path)
    return path


if __name__ == "__main__":
    from loss_v11 import record
    from scripts.trial_v13 import run

    output, name = sys.argv[1:]
    d = dict(dict(scenarios())[name], name=name)
    os.environ.update(HERMES_FAN_SEED=str(d["seed"]), HERMES_FAN_LOSS="0")
    record(Path(output), d, SOURCES, world, run)
