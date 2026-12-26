"""Run the declared worlds, retaining attempts and skipping only completed seeds."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SEEDS = [*range(707, 712), *range(800, 845)]
STRESS = [(850, "disconnected"), (851, "blind"), (852, "blind")]
HOME = [900, 901, 902]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--group", choices=["main", "stress", "indoor"], default="main")
    args = parser.parse_args()
    folder = args.destination.resolve() / args.group
    folder.mkdir(parents=True, exist_ok=True)
    plans = {"main": [(s, "none") for s in SEEDS], "stress": STRESS,
             "indoor": [(s, "none") for s in HOME]}
    failed = []
    for seed, fault in plans[args.group]:
        prior = list(folder.glob(f"{seed}-*.json"))
        if any(json.loads(p.read_text())["complete"] for p in prior):
            continue
        path = folder / f"{seed}-{len(prior)+1}.json"
        print(path.name, flush=True)
        child = subprocess.run([sys.executable, "scripts/trial_v7.py", str(path),
                                str(seed), "--fault", fault], cwd=ROOT)
        if child.returncode:
            failed.append(seed)
            if not path.exists() or len(failed) >= 3:
                break
    if failed:
        raise SystemExit(f"Incomplete worlds {failed}. Inspect the attempts before resuming.")


if __name__ == "__main__":
    main()
