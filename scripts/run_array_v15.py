"""Collect supplemental Gazebo launches. Use a clean tree, private log directory and serial lock."""

import argparse
import fcntl
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

import access_trial_v15
import array_trial_v15
import cadence_v15
import render_load_v15
from repeat_v15 import ROOT, env
from replay_array_v15 import LIMIT, TARGET, audit, inspect


def collect(home, cadence=False, renderer=False, access=False):
    spec = render_load_v15 if renderer else cadence_v15 if cadence else array_trial_v15
    if access:
        spec = access_trial_v15
    if (ROOT / ".env").exists() or (
        ROOT / "hermes_rover/memory/rover_memory.db"
    ).exists():
        raise RuntimeError("clean tree required")
    logs = home / "logs"
    traces = home / (
        "access"
        if access
        else "renderer"
        if renderer
        else "cadence"
        if cadence
        else "array"
    )
    logs.mkdir(exist_ok=True)
    traces.mkdir(exist_ok=True)
    previous = audit(
        traces, partial=True, cadence=cadence, renderer=renderer, access=access
    )
    count = Counter(previous["counts"])
    seq = Counter(r["name"] for r in previous["attempts"])
    for block in range(LIMIT):
        order = list(spec.scenarios())
        if block % 2:
            order.reverse()
        for key, _ in order:
            if (home / "PAUSE").exists():
                return
            if count[key] >= TARGET or seq[key] >= LIMIT:
                continue
            seq[key] += 1
            label = f"{key}-{seq[key]}"
            path = traces / (label + ".json.gz")
            if path.exists():
                raise ValueError("attempt exists")
            print("Starting", label, flush=True)
            with (logs / (label + ".log")).open("xb") as log:
                result = subprocess.run(
                    [
                        sys.executable,
                        str(Path(spec.__file__).relative_to(ROOT)),
                        str(path),
                        key,
                    ],
                    check=False,
                    cwd=ROOT,
                    env=env(ROOT),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            row = inspect(path, key)
            if result.returncode != 0 and row["complete"]:
                raise ValueError("inconsistent driver status")
            count[key] += int(row["complete"])
            print(row, flush=True)
    audit(traces, cadence=cadence, renderer=renderer, access=access)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("home", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--cadence", action="store_true")
    group.add_argument("--renderer", action="store_true")
    group.add_argument("--access", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    home = args.home.resolve()
    home.mkdir(parents=True, exist_ok=True)
    with (home / "series.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        collect(home, args.cadence, args.renderer, args.access)
