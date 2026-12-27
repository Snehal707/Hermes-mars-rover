"""Each attempted trial has a distinct path. Never replace a completed record."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.world_v8 import SEEDS

# Selected after inspecting the first study. These follow-ups cannot replace
# an observed primary outcome, including an early stop on a clear path.
REPEATS = (
    "rover_edge",
    "rover_invisible",
    "rover_offset",
    "rover_shoulder",
    "vacuum_beside",
    "vacuum_retry_1",
    "grade_-5_80",
    "rover_fixed",
    "vacuum_fixed",
)


def campaign(path, script, identifiers, jobs, keep_going=False):
    path.mkdir(parents=True, exist_ok=True)

    def trial(name):
        prior = sorted(path.glob(f"{name}-*.json.gz"))
        for item in prior:
            with gzip.open(item) as f:
                if json.load(f)["complete"]:
                    return True
        previous = max((int(p.name.removesuffix(".json.gz").rsplit("-", 1)[1]) for p in prior), default=0)
        target = path / f"{name}-{previous + 1}.json.gz"
        print(target.name, flush=True)
        p = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), str(target), str(name)], cwd=ROOT
        )
        return p.returncode == 0

    failures = []
    with ThreadPoolExecutor(jobs) as pool:
        for i in range(0, len(identifiers), jobs):
            batch = identifiers[i : i + jobs]
            failures.extend(k for k, ok in zip(batch, pool.map(trial, batch)) if not ok)
            if not keep_going and len(failures) >= 4:
                break
    if failures:
        raise SystemExit(f"Inspect incomplete attempts before resuming: {failures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("study", choices=("loss", "terrain", "isolated"))
    parser.add_argument("--jobs", type=int, default=1, choices=(1, 2))
    parser.add_argument("--only", nargs="+")
    parser.add_argument(
        "--keep-going",
        action="store_true",
        help="Attempt remaining unique cases once and report every failure at the end",
    )
    args = parser.parse_args()
    if args.study == "loss":
        script, names = "loss_v11.py", list(map(str, SEEDS))
    elif args.study == "isolated":
        if args.jobs != 1:
            parser.error("The isolated diagnostic runs use one server")
        script, names = "trial_v12.py", list(REPEATS)
    else:
        from scripts.world_v12 import scenarios

        script, names = "trial_v12.py", list(dict(scenarios()))
    if args.only:
        if not set(args.only).issubset(names):
            parser.error("unknown trial")
        names = list(dict.fromkeys(args.only))
    campaign(args.folder.resolve(), script, names, args.jobs, args.keep_going)
