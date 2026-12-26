"""Start fresh isolated Gazebo servers sequentially. Keep every attempt, including failures."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--start", type=int, default=707)
    parser.add_argument("--count", type=int, default=50)
    args = parser.parse_args()
    if not 1 <= args.count <= 100:
        parser.error("Choose 1 to 100 worlds")
    dest = args.destination.resolve()
    folder = dest / "worlds"
    folder.mkdir(exist_ok=True, parents=True)
    incomplete = []
    for seed in range(args.start, args.start + args.count):
        previous = list(folder.glob(f"{seed}-*.json"))
        if any(json.loads(p.read_text())["complete"] for p in previous):
            print(seed, "already complete", flush=True)
            continue
        attempt = len(previous) + 1
        out = folder / f"{seed}-{attempt}.json"
        print("World", seed, "attempt", attempt, flush=True)
        command = [sys.executable, "scripts/validate_missed.py", "--campaign", "--seed",
                   str(seed), "--output", str(out)]
        if 707 <= seed <= 711:
            command.extend(["--frames", str(dest / "frames" / str(attempt))])
        result = subprocess.run(command, cwd=ROOT)
        if result.returncode or not out.is_file() or not json.loads(out.read_text())["complete"]:
            incomplete.append(seed)
            if not out.exists() or len(incomplete) >= 3:
                break
    if incomplete:
        raise SystemExit(f"Incomplete attempts for {incomplete}. Check the environment before resuming.")


if __name__ == "__main__":
    main()
