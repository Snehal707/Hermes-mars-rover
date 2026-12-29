"""Verify and copy sensor evidence to a private checkpoint. Never replace a trace."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from repeat_v15 import ROOT, checked_path, plans


def checkpoint(home, dest):
    keys = {j["key"] for j in plans() if j["version"] == 15}
    seen = set()
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    for line in (home / "attempts.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["key"] not in keys or not row.get("trace"):
            continue
        n = row["number"]
        if type(n) is not int or n <= 0 or row["trace"] != "trace.json.gz":
            raise ValueError("unexpected trace identifier")
        label = row["key"].split("/")[-1]
        name = f"{label}-{n}.json.gz"
        source = checked_path(home, f"runs/{row['key']}/{n}/trace.json.gz")
        target = checked_path(dest, name)
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"] or name in seen:
            raise ValueError("altered or duplicate trace")
        if target.exists():
            if target.read_bytes() != data:
                raise ValueError("conflicting checkpoint")
        else:
            with target.open("xb") as out:
                out.write(data)
        seen.add(name)
    if seen != {p.name for p in dest.iterdir()}:
        raise ValueError("unaccounted checkpoint content")
    return len(seen)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--dest", type=Path, default=ROOT / "reports/v15/trials")
    args = parser.parse_args()
    os.umask(0o077)
    print(
        checkpoint(args.campaign.resolve(), args.dest.resolve()),
        "sensor traces retained",
    )
