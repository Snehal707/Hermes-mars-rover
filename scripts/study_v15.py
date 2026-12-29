"""Private Gazebo factorial test. Each arm loads a fixed controller at startup."""

import json
import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import compact_v14, world_v14

FILES = world_v14.SOURCES + [
    compact_v14.EXTRA,
    "scripts/reflect_v15.py",
    "scripts/study_v15.py",
    "scripts/echo_only_v15.py",
    "bridge/echo_v15.py",
]
ARMS = {
    "base": "bridge.server_v13",
    "lidar": "bridge.server_v14",
    "echo": "scripts.echo_only_v15",
    "both": "bridge.echo_v15",
}


def scenarios():
    pairs = dict(world_v14.scenarios())
    for profile in ("vacuum", "rover"):
        for fault in ("hidden", "low", "silent"):
            kind = "low_shifted" if fault == "low" else "both_missing"
            for arm in ARMS if fault != "silent" else ["both"]:
                cfg = pairs[f"pair_{profile}_{kind}_14"].copy()
                cfg.update(
                    version=14 if arm in ("lidar", "both") else 13, arm=arm, fault=fault
                )
                yield f"{profile}_{fault}_{arm}", cfg


def world(folder, d):
    path = (compact_v14 if d["profile"] == "rover" else world_v14).world(folder, d)
    sdf = folder / "perseverance/model.sdf"
    tree = ET.parse(sdf)
    tree.find(".//module_name").text = ARMS[d["arm"]]
    # All four arms see the same scene and publish the same sensor stream.
    # Low targets in this test lie below the beam. Silent targets do not reflect.
    surfaces = [["optical_reference", 0.02, 18.0]]
    if d["fault"] == "hidden":
        surfaces.append(["test_fixture", 0.18, 0.45])
    plugin = ET.SubElement(
        tree.find("model"),
        "plugin",
        filename="gz-sim-python-system-loader-system",
        name="gz::sim::systems::PythonSystemLoader",
    )
    ET.SubElement(plugin, "module_name").text = "scripts.reflect_v15"
    ET.SubElement(plugin, "reflectors").text = json.dumps(surfaces)
    tree.write(sdf)
    return path


if __name__ == "__main__":
    from loss_v11 import record
    from scripts.trial_v13 import run

    output, name = sys.argv[1:]
    cfg = dict(dict(scenarios())[name], name=name)
    os.environ.update(HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0")
    record(Path(output), cfg, FILES, world, run)
