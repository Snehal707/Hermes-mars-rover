"""Four longer Gazebo diagnostics using stored proposals. No new model calls."""

import argparse
import gzip
import uuid
from pathlib import Path

from v16.collect import encode
from v17.collect import durable, meta
from v17.missions import Mission, missions
from v17.physics import simulate
from v17.sensor import Reader

SEEDS = (70000, 70120, 71000, 71120)
TICKS = 900


def diagnostic_cases():
    return [c for c in missions() if c.seed in SEEDS]


def main():
    from v17.verify import Recorded, read, replay

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=False)
    for c in diagnostic_cases():
        source = read(
            Path(__file__).resolve().parents[1]
            / "reports/v17/live"
            / (c.key + ".json.gz")
        )
        replay(c, source)
        nonce = uuid.uuid4().hex
        marker = args.destination / (c.key + "-" + nonce + ".started")
        header = meta(c, nonce, True)
        durable(marker, encode(header))
        reader = Reader(nonce)
        try:
            b = Mission(c, reader.read, Recorded(source, False))
            simulate(c.profile, nonce, TICKS, b.before, b.after)
            durable(
                marker.with_suffix(".json.gz"),
                gzip.compress(encode({**header, **b.data()}), mtime=0),
            )
            marker.unlink()
        finally:
            reader.close()


if __name__ == "__main__":
    main()
