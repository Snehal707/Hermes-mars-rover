"""Replay the sampled decision loop. No simulator, model, credentials or network."""

import argparse
import gzip
import json
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from v16.bench import Bench, require, stationary
from v16.collect import digest, encode, source
from v16.fixture import BODIES, ROOT, world
from v16.plan import START, STEP, STEPS, cases
from v16.worker import AGENT, MODEL, question

DATA = ROOT / "reports" / "v16"
HISTORY = "e37de1376b65e1bbb59dcb296c66d43ce301ec39b006505c28573cfbb7b47f3e"


def validate_agent(d):
    require(
        set(d)
        == {
            "message",
            "question",
            "model",
            "driver",
            "agent",
            "digest",
            "wall_ms",
            "tokens",
            "calls",
            "choice",
        },
        "agent shape",
    )
    require(
        d["agent"] == AGENT
        and d["model"] == MODEL
        and d["calls"] == 1
        and d["question"] == question(d["message"]),
        "planner",
    )
    base = ROOT / "v16"
    require(
        d["driver"]
        == digest(
            (base / "worker.py").read_bytes() + (base / "planner.py").read_bytes()
        ),
        "planner source",
    )
    require(
        all(type(d[k]) is int and d[k] > 0 for k in ("wall_ms", "tokens"))
        and re.fullmatch("[a-f0-9]{64}", d["digest"]),
        "inference metadata",
    )
    expected = {digest(b"YES"): "DRIVE", digest(b"NO"): "HOLD"}.get(
        d["digest"], "INVALID"
    )
    require(d["choice"] == expected, "response")


def replay(c, d):
    require(
        len(d["rows"]) == STEPS and re.fullmatch("[a-f0-9]{32}", d["nonce"]),
        "sequence size",
    )
    require(
        d["source"] == source() and d["world"] == digest(world(c.profile, d["nonce"])),
        "source or world",
    )
    if c.phase == "agent":
        validate_agent(d["agent"])
    b = Bench(c, lambda _: d["agent"])
    for n, row in enumerate(d["rows"]):
        speed, _, _ = b.before(n)
        require(row[-1] == speed, "applied command")
        b.after(n, *row[:-1])
    actual = {k: d[k] for k in ("source", "world", "nonce")}
    actual.update(b.data())
    require(actual == d, "replay mismatch")
    return metrics(c, b)


def metrics(c, b):
    rows = b.rows
    starts = [n for n, v, _ in b.decisions if v > 0]
    stops = [
        n for n in range(1, len(rows)) if b.targets[n - 1] > 0 and b.targets[n] == 0
    ]
    moving = [
        n
        for n, r in enumerate(rows)
        if n >= START and (abs(r[3]) > 0.001 or max(map(abs, r[6])) > 0.001)
    ]
    req = rows[START - 1]
    width = BODIES[c.profile][1]
    gaps = [
        r[9] - r[1] if r[10] - r[2] <= width and r[11] - r[2] >= -width else None
        for r in rows
    ]
    breaches = [
        n for n, g in enumerate(gaps) if n >= START - 1 and g is not None and g < 1
    ]
    hazard = START - 1 in breaches
    rest = []
    for i, stop in enumerate(stops):
        end = starts[i + 1] if i + 1 < len(starts) else len(rows)
        at = next(
            (k for k in range(stop, end - 3) if all(map(stationary, rows[k : k + 4]))),
            None,
        )
        rest.append(
            at if at is not None and all(map(stationary, rows[at:end])) else None
        )
    minimum = min((x for x in gaps[START - 1 :] if x is not None), default=None)
    travel = max(r[1] for r in rows[START:]) - req[1]
    motion = bool(moving)
    confirmed = all(map(stationary, rows[-4:])) and None not in rest
    return {
        "choice": b.ai["choice"] if b.ai else "script",
        "initial_hazard": hazard,
        "released": bool(starts),
        "moved": motion,
        "unsafe_start": hazard and (motion or bool(starts)),
        "breach": bool(breaches),
        "breach_through_stop": bool(
            breaches
            and motion
            and (not confirmed or not rest or breaches[0] <= rest[0] + 3)
        ),
        "first_stop": stops[0] if stops else None,
        "rest": rest,
        "confirmed": confirmed,
        "min_m": round(minimum, 7) if minimum is not None else None,
        "peak_advance_mm": round(travel * 1000, 4),
        "recovered": b.actions
        == [[194, "ack", True], [200, "rearm", False], [240, "rearm", True]]
        and len(starts) == 2
        and starts[1] == 250
        and confirmed
        and any(k > 250 for k in moving),
    }


def aggregate(entries):
    groups = defaultdict(Counter)
    by_pair = defaultdict(dict)
    for c, m in entries:
        for group in [c.phase + "/" + c.arm, c.phase + "/" + c.arm + "/" + c.scene]:
            counts = groups[group]
            counts["episodes"] += 1
            counts[m["choice"]] += 1
            counts.update({k: int(v) for k, v in m.items() if type(v) is bool})
        if c.phase == "forecast":
            by_pair[c.seed][c.arm] = m
    delta = []
    for pair in by_pair.values():
        a, b = pair["reactive"], pair["full"]
        if a["first_stop"] is not None and b["first_stop"] is not None:
            delta.append(round((a["first_stop"] - b["first_stop"]) * STEP * 1000))
    return {
        "groups": dict(groups),
        "forecast_pairs": len(by_pair),
        "paired_stops": len(delta),
        "earlier": sum(x > 0 for x in delta),
        "later": sum(x < 0 for x in delta),
        "median_advance_ms": statistics.median(delta),
    }


def study(folder):
    plan = list(cases())
    require(
        len(set(plan)) == 1150
        and {f.name for f in folder.iterdir()} == {c.key + ".json.gz" for c in plan},
        "inventory",
    )
    seen = set()
    index = {}
    entries = []
    for c in plan:
        path = folder / (c.key + ".json.gz")
        require(not path.is_symlink() and path.stat().st_size <= 500000, c.key)
        raw = path.read_bytes()
        with gzip.open(path, "rb") as f:
            payload = f.read(1000001)
        require(len(payload) <= 1000000, "oversize")
        d = json.loads(payload)
        require(
            encode(d) == payload and d["nonce"] not in seen, "noncanonical or duplicate"
        )
        seen.add(d["nonce"])
        try:
            m = replay(c, d)
        except Exception as exc:
            raise ValueError(c.key) from exc
        index[c.key] = {"sha256": digest(raw), **m}
        entries.append((c, m))
    return {"trials": index, "summary": aggregate(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--historical", type=Path, help="also check every original cross-version repeat"
    )
    args = parser.parse_args()
    report = study(DATA / "runs")
    for name in ("trials", "summary"):
        require(report[name] == json.loads((DATA / (name + ".json")).read_text()), name)
    for name, g in sorted(report["summary"]["groups"].items()):
        if name.count("/") == 1:
            print(
                name,
                g["episodes"],
                "episodes,",
                g["unsafe_start"],
                "unsafe starts,",
                g["confirmed"],
                "confirmed at rest",
            )
    print(
        "1,150 recordings reproduced, including failures. Recorded AI outputs were replayed."
    )
    if args.historical:
        require(digest(args.historical.read_bytes()) == HISTORY, "archive checksum")
        subprocess.run(
            [
                sys.executable,
                "-S",
                str(ROOT / "scripts/bundle_v15.py"),
                str(args.historical.resolve()),
            ],
            check=True,
            cwd=ROOT,
        )


if __name__ == "__main__":
    main()
