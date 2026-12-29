"""Collect supplemental Gazebo launches. Use a clean tree, private log directory and serial lock."""

import argparse
from collections import Counter
import fcntl
import os
from pathlib import Path
import subprocess
import sys
from repeat_v15 import ROOT, env
from crosscheck_v15 import scenarios
from replay_crosscheck_v15 import audit, inspect_trial


def collect(home):
    logs = home / "logs"
    traces = home / "comparison"
    logs.mkdir(exist_ok=True)
    traces.mkdir(exist_ok=True)
    previous = audit(traces, partial=True)
    count = Counter(previous["counts"])
    seq = Counter(r["name"] for r in previous["attempts"])
    for _ in range(12):
        for key, _ in scenarios():
            if (home / "PAUSE").exists():
                return
            if count[key] >= 3 or seq[key] >= 12:
                continue
            seq[key] += 1
            label = f"{key}-{seq[key]}"
            path = traces / (label + ".json.gz")
            if path.exists():
                raise ValueError("attempt exists")
            print("Starting", label, flush=True)
            with (logs / (label + ".log")).open("xb") as log:
                result = subprocess.run(
                    [sys.executable, "scripts/crosscheck_v15.py", str(path), key],
                    cwd=ROOT,
                    env=env(ROOT),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            row = inspect_trial(path, key)
            if result.returncode != 0 and row["complete"]:
                raise ValueError("inconsistent driver status")
            count[key] += int(row["complete"])
            print(row, flush=True)
    audit(traces)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("home", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    home = args.home.resolve()
    home.mkdir(parents=True, exist_ok=True)
    with (home / "series.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        collect(home)
