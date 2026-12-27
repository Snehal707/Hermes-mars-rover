"""Follow-ups omit three unconsumed rover cameras. All safety inputs stay present."""

import os
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import tagged_v14, world_v14

EXTRA = "scripts/compact_v14.py"
UNUSED = ("hazcam_front", "hazcam_rear", "mastcam")


def world(folder, d):
    if d["profile"] != "rover":
        raise ValueError("rover only")
    path = (tagged_v14 if d["name"].startswith("tag_") else world_v14).world(folder, d)
    sdf = folder / "perseverance/model.sdf"
    model = ET.parse(sdf)
    base = model.find("model/link[@name='base_link']")
    for name in UNUSED:
        base.remove(base.find(f"sensor[@name='{name}']"))
    model.write(sdf)
    return path


if __name__ == "__main__":
    from loss_v11 import record
    from scripts.trial_v13 import run

    output, name = sys.argv[1:]
    spec = tagged_v14 if name.startswith("tag_") else world_v14
    d = dict(dict(spec.scenarios())[name], name=name, compact=True)
    os.environ.update(
        HERMES_FAN_SEED=str(d["seed"]), HERMES_FAN_LOSS=str(int(d["mode"] == "dropout"))
    )
    record(Path(output), d, spec.SOURCES + [EXTRA], world, run)
