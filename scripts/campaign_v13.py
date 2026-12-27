"""One pass per selected condition. Retain interrupted and pre-trigger attempts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.world_v13 import scenarios


def startup_lock(d):
    return bool(d["complete"] and d["cases"] and d["cases"][0]["name"] == "locked")


def truncated_stop(d):
    """A film ending during braking cannot establish rest."""
    return bool(
        d["complete"]
        and d.get("film")
        and d["cases"][-1]["status"] != "completed"
        and d["samples"][-1]["phase"] == "braking"
    )


def campaign(folder, names, jobs, studio=False):
    folder.mkdir(parents=True, exist_ok=True)

    def run(name):
        records = sorted(folder.glob(name + "-*.json.gz"))
        interruptions = sorted(folder.glob(name + "-*.interrupted"))
        for p in records:
            with gzip.open(p) as f:
                prior = json.load(f)
            if (
                prior["complete"]
                and not startup_lock(prior)
                and not truncated_stop(prior)
            ):
                return None
        target = folder / f"{name}-{len(records) + len(interruptions) + 1}.json.gz"
        print(target.name, flush=True)
        script = (
            "studio_v13.py" if studio and name.startswith("film") else "trial_v13.py"
        )
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / script), str(target), name],
            cwd=ROOT,
        )
        if result.returncode:
            return name
        with gzip.open(target) as f:
            data = json.load(f)
            return name if startup_lock(data) or truncated_stop(data) else None

    with ThreadPoolExecutor(jobs) as pool:
        failures = [n for n in pool.map(run, dict.fromkeys(names)) if n]
    if failures:
        raise SystemExit(f"Inspect unsuccessful attempts before resuming: {failures}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=1)
    parser.add_argument(
        "--groups",
        nargs="+",
        default=["loss", "control", "dynamic", "vacuum", "fault"],
        choices=("loss", "control", "dynamic", "vacuum", "fault", "film"),
    )
    parser.add_argument("--only", nargs="+", choices=dict(scenarios()))
    parser.add_argument(
        "--studio",
        action="store_true",
        help="Film only, 10 Hz extra cameras without shadows",
    )
    args = parser.parse_args()
    names = args.only or [n for n, _ in scenarios() if n.startswith(tuple(args.groups))]
    campaign(args.folder.resolve(), names, args.jobs, args.studio)
