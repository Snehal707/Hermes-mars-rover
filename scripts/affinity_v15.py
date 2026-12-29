"""Measure shared and split CPU sets without changing any safety deadline."""

import multiprocessing
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import cadence_v15
from scripts.array_trial_v15 import compute

FILES = cadence_v15.FILES + ["scripts/affinity_v15.py"]
world = cadence_v15.world
ALL = list(range(8))


def scenarios():
    original = dict(cadence_v15.scenarios())["mast_20"]
    for mode in ("shared", "split"):
        name = "cpu_" + mode
        masks = [[4], [6]] if mode == "split" else [ALL, ALL]
        parent = [0, 1, 2, 3, 5, 7] if mode == "split" else ALL
        yield (
            name,
            dict(
                original,
                name=name,
                renderer_threads=6,
                simulation_mask=parent,
                worker_masks=masks,
            ),
        )


def worker(pipe, mask):
    os.sched_setaffinity(0, mask)
    pipe.send(sorted(os.sched_getaffinity(0)))
    compute(pipe)


def measured_run(stack, d, link):
    from scripts.trial_v13 import run

    ctx = multiprocessing.get_context("spawn")
    children = []
    d.update(
        workload=[],
        observed_workers=[],
        observed_parent=sorted(os.sched_getaffinity(0)),
    )
    try:
        for mask in d["worker_masks"]:
            parent, child = ctx.Pipe()
            process = ctx.Process(target=worker, args=(child, mask), daemon=True)
            process.start()
            child.close()
            children.append((process, parent))
            if not parent.poll(10):
                raise RuntimeError("load startup")
            d["observed_workers"].append(parent.recv())
            if not parent.poll(10):
                raise RuntimeError("load start missing")
            parent.recv()
        if (
            d["observed_parent"] != d["simulation_mask"]
            or d["observed_workers"] != d["worker_masks"]
        ):
            raise RuntimeError("placement mismatch")
        run(stack, d, link)
    finally:
        for process, pipe in children:
            try:
                if process.is_alive():
                    pipe.send(True)
                if pipe.poll(3):
                    d["workload"].append(pipe.recv())
            except (BrokenPipeError, EOFError):
                pass
            finally:
                pipe.close()
                process.join(2)
                if process.is_alive():
                    process.terminate()
                    process.join(2)
        if len(d["workload"]) != d["workers"]:
            raise RuntimeError("load measurement missing")


if __name__ == "__main__":
    from loss_v11 import record

    output, key = sys.argv[1:]
    cfg = dict(scenarios())[key]
    if sorted(os.sched_getaffinity(0)) != ALL:
        raise RuntimeError("test expects eight CPUs")
    os.sched_setaffinity(0, cfg["simulation_mask"])
    os.environ.update(
        HERMES_FAN_SEED=str(cfg["seed"]), HERMES_FAN_LOSS="0", LP_NUM_THREADS="6"
    )
    record(Path(output), cfg, FILES, world, measured_run)
