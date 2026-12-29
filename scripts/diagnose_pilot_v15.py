"""Exercise the broken v6 logging path separately from the corrected seed 707."""

import argparse
import fcntl
import json
import os
import time
from pathlib import Path

from repeat_v15 import plans, run


def diagnose(home):
    task = next(j for j in plans() if j["key"] == "v6/worlds/707")
    task["source"] = "reports/v6/worlds/707-1.json"
    out = home / "diagnostics" / "v6-camera"
    out.mkdir(parents=True, exist_ok=True)
    for number in range(1, 4):
        if (home / "PAUSE").exists():
            return
        folder = out / str(number)
        if folder.exists():
            continue
        folder.mkdir()
        start = time.time()
        print("v6 camera logger diagnostic", number, flush=True)
        result = run(task, folder, home)
        result.update(started=start, ended=time.time(), number=number)
        (folder / "diagnostic.json").write_text(json.dumps(result) + "\n")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("home", type=Path)
    home = cli.parse_args().home.resolve()
    os.umask(0o077)
    with (home / "campaign.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        diagnose(home)
