"""Paired mast cadence experiment with two concurrent CPU workers."""

import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import array_trial_v15 as base

FILES = base.FILES + ["scripts/cadence_v15.py"]


def scenarios():
    original = dict(base.scenarios())["rover_concealed"]
    for hz in (10, 20):
        key = f"mast_{hz}"
        yield key, dict(original, name=key, workers=2, mast_hz=hz)


def world(folder, cfg):
    path = base.world(folder, cfg)
    sdf = folder / "perseverance/model.sdf"
    tree = ET.parse(sdf)
    hz = tree.find(".//sensor[@name='supercam_lidar']/update_rate")
    if hz.text != "10" or cfg["mast_hz"] not in (10, 20):
        raise ValueError("unexpected mast configuration")
    hz.text = str(cfg["mast_hz"])
    tree.write(sdf)
    return path


if __name__ == "__main__":
    from loss_v11 import record

    output, key = sys.argv[1:]
    cfg = dict(scenarios())[key]
    os.environ.update(HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0")
    record(Path(output), cfg, FILES, world, base.measured_run)
