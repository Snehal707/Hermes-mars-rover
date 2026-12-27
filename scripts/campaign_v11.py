"""Run a fixed comparison in fresh local simulation partitions, preserving every attempt."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def plan():
    for profile in ("rover", "vacuum"):
        for seed in (852, 851):
            yield f"{profile}-offset-{seed}", (profile, "offset", .10, .5, seed)
        for mode in ("front", "edge", "beside", "hidden", "visible", "visual_only",
                     "drive_unplugged", "feedback_unplugged", "emergency", "monitor_loss"):
            yield f"{profile}-{mode}", (profile, mode, .10, .5, 852)
        for speed in (.06, .10, .15):
            for brake in (.25, .5):
                yield (f"{profile}-approach-{round(speed*100)}-{round(brake*100)}",
                       (profile, "approach", speed, brake, 852))
        yield f"{profile}-intrusion", (profile, "intrusion", .15, .25, 852)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--only", choices=dict(plan()), nargs="+")
    args = parser.parse_args()
    folder = args.folder.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    failed = []
    for key, (profile, mode, speed, brake, seed) in plan():
        if args.only and key not in args.only:
            continue
        attempts = sorted(folder.glob(key+"-[0-9]*.json"))
        if any(json.loads(p.read_bytes())["complete"] for p in attempts):
            continue
        path = folder / f"{key}-{len(attempts)+1}.json"
        print(path.name, flush=True)
        result = subprocess.run([sys.executable, "scripts/trial_v11.py", str(path), profile, mode,
                                 "--brake", str(brake), "--speed", str(speed), "--seed", str(seed)], cwd=ROOT)
        if result.returncode or not json.loads(path.read_bytes())["complete"]:
            failed.append(path.name)
            if len(failed) >= 3:
                break
    if failed:
        raise SystemExit(f"Review incomplete attempts before resuming: {failed}")


if __name__ == "__main__":
    main()
