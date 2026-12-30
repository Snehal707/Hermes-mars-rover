"""Fresh Gazebo data. Save the start before simulation and publish each recording atomically."""

import argparse
import gzip
import os
import uuid
from pathlib import Path

from v16.collect import digest, encode, source
from v17.physics import simulate
from v17.sensor import Reader, scene
from v17.study import Run, comparisons


def meta(c, nonce, agent):
    names = ["guard", "sensor", "physics", "collect", "study"]
    if agent:
        names += ["missions", "planner", "worker"]
    root = Path(__file__).parent
    return dict(
        nonce=nonce,
        source=digest(
            source().encode()
            + b"".join((root / (name + ".py")).read_bytes() for name in names)
        ),
        world=digest(scene(c.profile, nonce, c.phase == "blind")),
    )


def durable(path, data):
    with path.open("xb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def steps(c):
    return 540 if c.phase == "mission" else 430


def record(home, c, ask=None):
    home.mkdir(exist_ok=True, parents=True)
    dest = home / (c.key + ".json.gz")
    if dest.exists():
        raise FileExistsError(dest)
    nonce = uuid.uuid4().hex
    attempt = home / (c.key + "-" + nonce + ".started")
    header = meta(c, nonce, ask is not None)
    durable(attempt, encode(header))
    reader = Reader(nonce)
    try:
        if ask is None:
            b = Run(c, reader.read)
        else:
            from v17.missions import Mission

            b = Mission(c, reader.read, ask)
        try:
            simulate(c.profile, nonce, steps(c), b.before, b.after, c.phase == "blind")
        except Exception:
            durable(attempt.with_suffix(".incomplete"), encode(b.data()))
            raise
        data = gzip.compress(encode({**header, **b.data()}), compresslevel=6, mtime=0)
        temp = attempt.with_suffix(".partial")
        durable(temp, data)
        # Only one collector per shard. Exclusive hard link protects completed runs.
        os.link(temp, dest)
        temp.unlink()
        attempt.unlink()
        print(c.key, digest(data), flush=True)
    finally:
        reader.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("home", type=Path)
    parser.add_argument("phase", choices=("matched", "live"))
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--of", type=int, default=1)
    args = parser.parse_args()
    if not 0 <= args.shard < args.of:
        parser.error("invalid shard")
    ask = None
    plan = comparisons()
    if args.phase == "live":
        from v17.missions import missions
        from v17.planner import Planner

        plan = missions()
        ask = Planner()
    try:
        for c in list(plan)[args.shard :: args.of]:
            if args.resume and (args.home / (c.key + ".json.gz")).is_file():
                continue
            record(args.home, c, ask)
    finally:
        if ask:
            ask.close()


if __name__ == "__main__":
    main()
