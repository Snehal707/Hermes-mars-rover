"""Paired Gazebo follow-up. Keep the 20 Hz mast, workload and deadlines fixed."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import cadence_v15
from scripts.array_trial_v15 import measured_run

FILES = cadence_v15.FILES + ["scripts/render_load_v15.py"]
world = cadence_v15.world


def scenarios():
    cfg = dict(cadence_v15.scenarios())["mast_20"]
    for n in [6, 2]:
        name = f"renderer_{n}"
        yield name, dict(cfg, name=name, renderer_threads=n)


if __name__ == "__main__":
    from loss_v11 import record

    output, name = sys.argv[1:]
    cfg = dict(scenarios())[name]
    os.environ.update(
        HERMES_FAN_SEED=str(cfg["seed"]),
        HERMES_FAN_LOSS="0",
        LP_NUM_THREADS=str(cfg["renderer_threads"]),
    )
    record(Path(output), cfg, FILES, world, measured_run)
