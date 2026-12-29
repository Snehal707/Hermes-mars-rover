"""Recompute the v16 experiments. --full additionally replays the v15 repeat archive."""

import argparse
import gzip
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from v16.bench import require
from v16.collect import digest, encode
from v16.integration import Sequence, design, provenance
from v16.plan import STEPS
from v16.verify import DATA, HISTORY, metrics, study, validate_agent


def followups(folder):
    grid = list(design())
    require(
        {p.name for p in folder.iterdir()} == {c.key + ".json.gz" for c in grid},
        "follow-up inventory",
    )
    seen = set()
    results = {}
    for c in grid:
        path = folder / (c.key + ".json.gz")
        require(not path.is_symlink() and path.stat().st_size <= 500000, c.key)
        with gzip.open(path, "rb") as f:
            payload = f.read(1000001)
        d = json.loads(payload)
        require(
            len(payload) <= 1000000
            and payload == encode(d)
            and len(d["rows"]) == STEPS,
            "format",
        )
        nonce = d["nonce"]
        require(re.fullmatch("[0-9a-f]{32}", nonce) and nonce not in seen, "nonce")
        seen.add(nonce)
        for _, answer in d["calls"]:
            validate_agent(answer)
        responses = iter(d["calls"])
        b = Sequence(c, lambda _: next(responses)[1], lambda: d["exit_code"])
        for n, row in enumerate(d["rows"]):
            speed, _, _ = b.before(n)
            require(speed == row[-1], "speed mismatch")
            b.after(n, *row[:-1])
        require(
            encode({**provenance(c, nonce), **b.data()}) == payload, "follow-up replay"
        )
        m = metrics(c, b)
        m.pop("choice")
        m.pop("recovered")
        results[c.key] = dict(
            **m,
            sha256=digest(path.read_bytes()),
            choices=[a["choice"] for _, a in b.calls],
            actions=b.actions,
            decisions=b.decisions,
            exit_code=b.exit_code,
        )
    return results


def verify_history(path):
    with path.open("rb") as f:
        require(
            hashlib.file_digest(f, "sha256").hexdigest() == HISTORY,
            "historical ZIP checksum",
        )
    subprocess.run(
        [
            sys.executable,
            "-S",
            str(ROOT / "scripts/bundle_v15.py"),
            str(path.resolve()),
        ],
        check=True,
        cwd=ROOT,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    parser.add_argument(
        "--historical",
        type=Path,
        help="path to downloaded historical ZIP (enables full mode)",
    )
    args = parser.parse_args()
    result = study(DATA / "runs")
    result["followups"] = followups(DATA / "integration")
    for name, report in result.items():
        require(
            encode(report)
            == encode(json.loads((DATA / (name + ".json")).read_bytes())),
            name,
        )
    summary = result["summary"]
    for name, g in sorted(summary["groups"].items()):
        if name.count("/") == 1:
            print(
                f"{name:22s} {g['episodes']:3} trials   {g['unsafe_start']:2} unsafe starts   {g['confirmed']:3} ended at rest"
            )
    for arm in ("reactive", "full"):
        row = summary["groups"]["forecast/" + arm]
        print(
            f"{arm}  {row['breach']} clearance breaches, {row['breach_through_stop']} through rest confirmation"
        )
    print(
        "1,150 main trials + 9 follow-ups reproduced from recorded inputs. This includes unsafe outcomes.",
        flush=True,
    )
    if args.full or args.historical:
        verify_history(args.historical or ROOT / "HERMES-repeat-evidence.zip")


if __name__ == "__main__":
    main()
