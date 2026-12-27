"""Use the identical ticket, driver, exposure and operator procedure in both arms."""

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.world_v14 import scenarios, world, SOURCES
from scripts.trial_v13 import run
from loss_v11 import record

if __name__ == "__main__":
    output, name = sys.argv[1:]
    d = dict(dict(scenarios())[name], name=name)
    os.environ.update(
        HERMES_FAN_SEED=str(d["seed"]), HERMES_FAN_LOSS=str(int(d["mode"] == "dropout"))
    )
    record(Path(output), d, SOURCES, world, run)
