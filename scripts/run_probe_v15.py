"""Fixed round counts, alternating launch order, no overwriting or dropping failed attempts."""

import argparse
import fcntl
from importlib import import_module
import os
from pathlib import Path
import subprocess
import sys
from repeat_v15 import ROOT, env, read, digest

PLAN = {
    "default": ("default_load_v15", 6),
    "affinity": ("affinity_v15", 6),
    "scatter": ("scatter_trial_v15", 4),
    "reference": ("reference_trial_v15", 3),
}


def order(spec, n):
    keys = list(dict(spec.scenarios()))
    for i in range(1, n + 1):
        for key in keys if i % 2 else reversed(keys):
            yield key, f"{key}-{i}"


def collect(home, group):
    module, n = PLAN[group]
    spec = import_module(module)
    if (ROOT / ".env").exists() or (
        ROOT / "hermes_rover/memory/rover_memory.db"
    ).exists():
        raise RuntimeError("clean tree required")
    logs = home / "logs"
    logs.mkdir(exist_ok=True)
    dest = home / group
    dest.mkdir(exist_ok=True)
    for key, label in order(spec, n):
        if (home / "PAUSE").exists():
            return
        path = dest / (label + ".json.gz")
        if path.exists():
            d = read(path)
            if d["name"] != key or d["sha256"] != {
                f: digest(ROOT / f) for f in spec.FILES
            }:
                raise ValueError("changed attempt")
            continue
        print("Starting", label, flush=True)
        with (logs / (label + ".log")).open("xb") as log:
            r = subprocess.run(
                [
                    sys.executable,
                    str(Path(spec.__file__).relative_to(ROOT)),
                    str(path),
                    key,
                ],
                env=env(ROOT),
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        d = read(path)
        print(
            label,
            d["complete"],
            d.get("category", d.get("failure")),
            [(c.get("status"), c.get("reason")) for c in d.get("cases", [])],
            flush=True,
        )
        if (r.returncode == 0) != d["complete"]:
            raise RuntimeError("inconsistent driver status")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    cli.add_argument("group", choices=PLAN)
    args = cli.parse_args()
    os.umask(0o077)
    home = args.folder.resolve()
    home.mkdir(parents=True, exist_ok=True)
    with (home / "probe.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        collect(home, args.group)
