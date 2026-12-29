"""One private server per run. Never overwrite earlier retries."""

import argparse
from pathlib import Path
import subprocess
import sys
from study_v15 import ROOT, scenarios

if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    cli.add_argument("--only", nargs="+")
    args = cli.parse_args()
    names = dict(scenarios())
    args.folder.mkdir(exist_ok=True, parents=True)
    failed = []
    for name in args.only or names:
        if name not in names:
            raise SystemExit("unknown case")
        prior = list(args.folder.glob(name + "-*.json.gz"))
        if prior and not args.only:
            continue
        path = args.folder / f"{name}-{len(prior) + 1}.json.gz"
        print(path.name, flush=True)
        result = subprocess.run(
            [sys.executable, "scripts/study_v15.py", str(path.resolve()), name],
            cwd=ROOT,
        )
        if result.returncode:
            failed.append(name)
    if failed:
        raise SystemExit(f"Check retained attempts: {failed}")
