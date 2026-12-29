"""Recompute descriptive statistics from a fixed, de-identified repeat ledger.

--campaign replays private originals. --check audits the compact release data only.
"""

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

from repeat_v15 import (
    LIMIT,
    ROOT,
    TARGET,
    checked_path,
    digest,
    plans,
    read,
    reviewed_rows,
)

from scripts import (
    replay_delay,
    replay_v8,
    replay_v10,
    replay_v12,
    replay_v13,
    replay_v14,
)
from scripts.score_evidence import verify

DATA = ROOT / "reports/v15/repeats.json"
TIMING = ("zero_ms", "rest_ms", "travel_mm")
WATCH = {
    "v8/worlds": replay_v8.crash,
    "v10/worlds": replay_v10.crash,
    "v12/loss": replay_v12.loss_trial,
}
FIELDS = ("key", "number", "sha256", "recorded", "verification", "code", "error")


def family(key):
    prefix, name = key.rsplit("/", 1)
    if prefix in WATCH or (
        prefix == "v13/trials" and re.fullmatch("loss[0-9]{4}", name)
    ):
        return "monitor"
    if prefix == "v9/worlds":
        return "operator"
    if prefix == "v14/trials" and name.startswith("pair_"):
        return "perception"
    return None


def measure(key, d):
    group = family(key)
    prefix = key.rsplit("/", 1)[0]
    if group == "monitor":
        if prefix in WATCH:
            item = WATCH[prefix](d)
        else:
            (item,) = (
                c for c in replay_v13.trial(d)["items"] if c["case"] == "monitor"
            )
        return {k: item[k] for k in ("late", *TIMING)}
    if group == "operator":
        item = replay_delay.trial(d)
        return {k: item[k] for k in ("blocked", "recovered")}
    if group == "perception":
        (item,) = (
            c for c in replay_v14.evaluate(d)["items"] if c["case"] == "exposure"
        )
        return {"starts": item["starts"]}


def compact(home, rows):
    for row in rows:
        result = {k: row[k] for k in FIELDS if k in row}
        path = checked_path(home, f"runs/{row['key']}/{row['number']}/{row['trace']}")
        verify(digest(path) == row["sha256"], "changed recording")
        if row["recorded"] and family(row["key"]):
            result["measurement"] = measure(row["key"], read(path))
        yield result


def describe(values):
    """Nearest-rank p95. A repeated seed is not a new sampled environment."""
    verify(
        values
        and all(
            type(v) in (float, int) and math.isfinite(v) and v >= 0 for v in values
        ),
        "invalid measurement",
    )
    return {
        "median": round(median(values), 4),
        "p95": sorted(values)[math.ceil(0.95 * len(values)) - 1],
        "maximum": max(values),
    }


def natural(v):
    return type(v) is int and v >= 0


def summarize(rows):
    plan = {j["key"]: j for j in plans()}
    seen = set()
    tries = Counter()
    credits = Counter()
    methods = Counter()
    monitor = defaultdict(list)
    starts = defaultdict(list)
    operator = []
    for row in rows:
        key = row["key"]
        verify(
            key in plan and not set(row).difference(FIELDS + ("measurement",)),
            "unknown field or condition",
        )
        tries[key] += 1
        verify(
            natural(row["number"])
            and tries[key] == row["number"] <= LIMIT
            and credits[key] < TARGET,
            "invalid sequence",
        )
        sha = row["sha256"]
        verify(
            re.fullmatch("[0-9a-f]{64}", sha) and sha not in seen,
            "invalid or duplicate digest",
        )
        seen.add(sha)
        verify(type(row["recorded"]) is bool, "invalid credit")
        if not row["recorded"]:
            verify(
                "measurement" not in row and "verification" not in row,
                "unverified observation",
            )
            continue
        method = row["verification"]
        verify(
            method in ("driver assertions", "stream replay", "sensor replay")
            and "error" not in row
            and (
                row.get("code") == 0 or ("code" not in row and key.startswith("v15/"))
            ),
            "invalid verification",
        )
        credits[key] += 1
        methods[method] += 1
        group = family(key)
        if not group:
            verify("measurement" not in row, "unexpected observation")
            continue
        m = row["measurement"]
        if group == "monitor":
            verify(
                set(m) == {"late", *TIMING} and natural(m["late"]),
                "invalid watchdog observation",
            )
            monitor[key.split("/")[0]].append((key, m))
        elif group == "operator":
            verify(
                set(m) == {"blocked", "recovered"}
                and natural(m["blocked"])
                and type(m["recovered"]) is bool,
                "invalid handoff",
            )
            operator.append(m)
        else:
            verify(set(m) == {"starts"} and natural(m["starts"]), "invalid start count")
            starts[key.rsplit("_", 1)[1]].append(m["starts"] > 0)
    verify(
        set(tries) == set(plan)
        and all(credits[k] == TARGET or tries[k] == LIMIT for k in tries),
        "unfinished ledger",
    )
    versions = {}
    for v in range(1, 16):
        keys = [k for k in plan if plan[k]["version"] == v]
        versions[str(v)] = {
            "conditions": len(keys),
            "attempts": sum(tries[k] for k in keys),
            "recordings": sum(credits[k] for k in keys),
            "full": sum(credits[k] == TARGET for k in keys),
        }
    metrics = {}
    for v, samples in monitor.items():
        late = Counter(k for k, m in samples if m["late"])
        metrics[v] = dict(
            recordings=len(samples),
            late_trials=sum(late.values()),
            seeds_with_late=len(late),
            late_every_repeat=sum(n == TARGET for n in late.values()),
            **{field: describe([m[field] for _, m in samples]) for field in TIMING},
        )
    return {
        "attempts": len(rows),
        "recordings": sum(credits.values()),
        "methods": dict(methods),
        "versions": versions,
        "shortfall": {k: TARGET - credits[k] for k in plan if credits[k] < TARGET},
        "monitor": metrics,
        "operator": {
            "recordings": len(operator),
            "blocked": sum(m["blocked"] for m in operator),
            "recovered": sum(m["recovered"] for m in operator),
        },
        "perception": {
            v: {"exposures": len(items), "with_start": sum(items)}
            for v, items in starts.items()
        },
    }


def generate(home):
    rows = list(
        compact(home, reviewed_rows(home, {j["key"]: j for j in plans()}, set()))
    )
    return {"rows": rows, "summary": summarize(rows)}


def check(data):
    s = summarize(data["rows"])
    verify(data["summary"] == s, "summary mismatch")
    verify(
        (s["attempts"], s["recordings"], len(s["shortfall"])) == (3169, 2812, 18),
        "wrong campaign",
    )
    return s


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--campaign", type=Path, help="replay private raw traces")
    cli.add_argument("--output", type=Path, default=DATA)
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    if args.campaign:
        data = generate(args.campaign.resolve())
        check(data)
        if args.check:
            verify(data == read(args.output), "raw trace mismatch")
        else:
            args.output.write_text(
                json.dumps(data, allow_nan=False, separators=(",", ":")) + "\n"
            )
    elif not args.check:
        cli.error("use --check or --campaign")
    print(json.dumps(check(read(args.output)), indent=2))
