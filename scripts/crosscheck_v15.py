"""Hold the silent scene fixed, then shift its collision behind the reference."""

import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import study_v15

FILES = study_v15.FILES + ["scripts/crosscheck_v15.py", "bridge/crosscheck_v15.py"]


def scenarios():
    for original, cfg in study_v15.scenarios():
        if cfg["fault"] == "silent":
            for label, shift in (("displaced", 1.6), ("concealed", 3.2)):
                name = f"{cfg['profile']}_{label}"
                yield name, dict(cfg, name=name, shift=shift)


def world(folder, cfg):
    path = study_v15.world(folder, cfg)
    scene = ET.parse(path)
    pose = scene.find("world/model[@name='test_fixture']/link/collision/pose")
    if pose.text != "1.6 0 0 0 0 0":
        raise ValueError("unexpected original collision offset")
    pose.text = f"{cfg['shift']} 0 0 0 0 0"
    scene.write(path)
    sdf = folder / "perseverance/model.sdf"
    tree = ET.parse(sdf)
    module = tree.find(".//module_name")
    if module.text != "bridge.echo_v15":
        raise ValueError("unexpected base controller")
    module.text = "bridge.crosscheck_v15"
    tree.write(sdf)
    return path


if __name__ == "__main__":
    from loss_v11 import record
    from scripts.trial_v13 import run

    output, name = sys.argv[1:]
    cfg = dict(scenarios())[name]
    os.environ.update(HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0")
    record(Path(output), cfg, FILES, world, run)
