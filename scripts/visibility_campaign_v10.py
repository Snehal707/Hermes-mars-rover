"""Run the fixed reference-point, outage and in-motion challenge set."""
import json
from pathlib import Path
import subprocess
import sys


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 scripts/visibility_campaign_v10.py OUTPUT_DIRECTORY")
    root = Path(__file__).resolve().parents[1]
    folder = Path(sys.argv[1]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    failed = []
    for mode in ("hidden", "offset", "disconnected", "intrusion"):
        for seed in (851, 852):
            prior = list(folder.glob(f"{mode}-{seed}-*.json"))
            if any(p.stat().st_size and json.loads(p.read_text())["complete"] for p in prior):
                continue
            attempt = max([int(p.stem.split("-")[-1]) for p in prior], default=0)+1
            output = folder / f"{mode}-{seed}-{attempt}.json"
            print(output.name, flush=True)
            result = subprocess.run([sys.executable, "scripts/visibility_v10.py", str(output),
                                     mode, str(seed)], cwd=root)
            if result.returncode:
                failed.append(output.name)
    if failed:
        raise SystemExit(f"Review incomplete attempts before resuming: {failed}")


if __name__ == "__main__":
    main()
