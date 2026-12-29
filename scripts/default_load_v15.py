"""Fixed follow-up at the unchanged 10 Hz default, with shared CPUs as in the 20 Hz comparison."""

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import affinity_v15

FILES = affinity_v15.FILES + ["scripts/default_load_v15.py"]
world = affinity_v15.world


def scenarios():
    cfg = dict(affinity_v15.scenarios())["cpu_shared"]
    yield "default_10", dict(cfg, name="default_10", mast_hz=10)


if __name__ == "__main__":
    from loss_v11 import record

    output, key = sys.argv[1:]
    cfg = dict(scenarios())[key]
    if sorted(os.sched_getaffinity(0)) != affinity_v15.ALL:
        raise RuntimeError("test expects eight CPUs")
    os.environ.update(
        HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0", LP_NUM_THREADS="6"
    )
    record(Path(output), cfg, FILES, world, affinity_v15.measured_run)
