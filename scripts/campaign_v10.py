"""Run fresh isolated servers, never overwriting a prior attempt."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.world_v8 import SEEDS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, choices=(1, 2), default=1)
    parser.add_argument("--limit", type=int, default=len(SEEDS))
    args = parser.parse_args()
    folder = args.folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)

    def trial(seed):
        prior = list(folder.glob(f"{seed}-*.json"))
        if any(p.stat().st_size and json.loads(p.read_text())["complete"] for p in prior):
            return True
        attempt = max([int(p.stem.split("-")[-1]) for p in prior], default=0)+1
        output = folder / f"{seed}-{attempt}.json"
        print(output.name, flush=True)
        result = subprocess.run([sys.executable, "scripts/trial_v10.py", str(output), str(seed)], cwd=ROOT)
        return result.returncode == 0 and json.loads(output.read_text())["complete"]

    failures = []
    with ThreadPoolExecutor(args.jobs) as pool:
        for i in range(0, min(len(SEEDS), args.limit), args.jobs):
            batch = SEEDS[i:min(i+args.jobs, args.limit)]
            failures.extend(seed for seed, ok in zip(batch, pool.map(trial, batch)) if not ok)
            if len(failures) >= 3:
                break
    if failures:
        raise SystemExit(f"Inspect incomplete attempts before resuming: {failures}")


if __name__ == "__main__":
    main()
