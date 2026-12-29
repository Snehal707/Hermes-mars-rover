"""Exercise privileged point returns in the omitted visual scene."""

import json
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import array_trial_v15

FILES = array_trial_v15.FILES + [
    "bridge/scatter_v15.py",
    "scripts/points_v15.py",
    "scripts/scatter_trial_v15.py",
]


def scenarios():
    original = dict(array_trial_v15.scenarios())
    for variant in ("point", "drop"):
        for profile in ("rover", "vacuum"):
            name = profile + "_" + variant
            yield (
                name,
                dict(
                    original[profile + "_omitted"],
                    name=name,
                    drop_near=variant == "drop",
                ),
            )


def world(folder, cfg):
    world = array_trial_v15.world(folder, cfg)
    models = [
        m.attrib["name"]
        for m in ET.parse(world).findall("world/model")
        if len(m.findall("link")) == 1
    ]
    path = folder / "perseverance/model.sdf"
    tree = ET.parse(path)
    module = tree.find(".//module_name")
    if module.text != "bridge.array_v15":
        raise ValueError("controller mismatch")
    module.text = "bridge.scatter_v15"
    plugin = ET.SubElement(
        tree.find("model"),
        "plugin",
        filename="gz-sim-python-system-loader-system",
        name="gz::sim::systems::PythonSystemLoader",
    )
    ET.SubElement(plugin, "module_name").text = "scripts.points_v15"
    ET.SubElement(plugin, "sources").text = json.dumps(models)
    ET.SubElement(plugin, "drop_near").text = "yes" if cfg["drop_near"] else "no"
    tree.write(path)
    return world


if __name__ == "__main__":
    from loss_v11 import record
    from scripts.trial_v13 import run

    output, key = sys.argv[1:]
    cfg = dict(scenarios())[key]
    os.environ.update(
        HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0", LP_NUM_THREADS="6"
    )
    record(Path(output), cfg, FILES, world, run)
