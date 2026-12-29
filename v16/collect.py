"""Each fresh world is an append-only attempt. Resume only after inspecting failures."""

import argparse
import gzip
import json
import uuid
from hashlib import sha256
from pathlib import Path

from v16.bench import Bench
from v16.fixture import ROOT, simulate, world
from v16.plan import STEPS, cases


def digest(data):
    return sha256(data).hexdigest()


def source():
    names = ["v16/" + n + ".py" for n in ("plan", "bench", "fixture", "collect")]
    names += [
        "hermes_safety/__init__.py",
        "scripts/world_v11.py",
        "simulation/models/perseverance/model.sdf",
        "scripts/points_v15.py",
        "scripts/reference_v15.py",
        "bridge/scatter_v15.py",
        "bridge/geometry_v11.py",
        "bridge/safety_supervisor.py",
    ]
    return digest(b"".join((ROOT / name).read_bytes() for name in names))


def encode(data):
    return json.dumps(
        data, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def record(home, c, ask=None):
    home.mkdir(exist_ok=True, parents=True)
    dest = home / (c.key + ".json.gz")
    if dest.exists():
        raise FileExistsError(dest)
    nonce = uuid.uuid4().hex
    attempt = home / (c.key + "-" + nonce + ".started")
    meta = {
        "nonce": nonce,
        "source": source(),
        "world": digest(world(c.profile, nonce)),
    }
    attempt.write_bytes(encode(meta))
    b = Bench(c, ask)
    try:
        simulate(c.profile, nonce, STEPS, b.before, b.after)
        data = gzip.compress(encode({**meta, **b.data()}), compresslevel=6, mtime=0)
        with dest.open("xb") as f:
            f.write(data)
    except Exception:
        attempt.with_suffix(".incomplete").write_bytes(encode(b.data()))
        raise
    attempt.unlink()
    print(c.key, digest(data), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("phase", choices=("portable", "sensing", "forecast", "agent"))
    parser.add_argument("--profile", choices=("rover", "vacuum", "cart"))
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    ask = None
    if args.phase == "agent":
        from v16.planner import Planner

        ask = Planner()
    for c in cases():
        if c.phase == args.phase and (not args.profile or c.profile == args.profile):
            if args.resume and (args.home / (c.key + ".json.gz")).is_file():
                continue
            record(args.home, c, ask)


if __name__ == "__main__":
    main()
