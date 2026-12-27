"""Separate fixed-target follow-up. Require a further 0.5 s of simulated rest."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import bench_v14

FILES = bench_v14.FILES + ["scripts/settle_v14.py"]


def extended(stack, d, link):
    from bridge.confirmed_v11 import Feedback
    from trial_v7 import wait

    observer = Feedback()
    stack.callback(observer.close)
    bench_v14.exercise(stack, d, link)
    end = d["samples"][-1]
    wait(lambda: observer.read() and observer.read()["sim"] >= end["sim"] + 0.5, 8)
    with observer.lock:
        after = [r for r in observer.rows if r["seq"] > end["seq"]]
    d["samples"].extend(after)
    d["extra_from"] = end["seq"]
    if not after or any(
        r["phase"] != "rest" or r["still"] < 4 or r["target"] for r in after
    ):
        raise RuntimeError("rest not sustained")


if __name__ == "__main__":
    from loss_v11 import record

    output, name = sys.argv[1:]
    d = dict(dict(bench_v14.conditions())[name], name=name, cases=[], extended=True)
    record(Path(output), d, FILES, bench_v14.world, extended)
