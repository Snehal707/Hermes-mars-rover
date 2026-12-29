"""Audit the access and rendering experiments and map the unresolved originals."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay_array_v15 import (
    BASE,
    LIMIT,
    TARGET,
    audit,
    load,
    render_load_v15,
    verify,
)
from statistics_v15 import check


def crosswalk(history, rows):
    missing = check(history)["shortfall"]
    attempts = Counter(r["key"] for r in history["rows"])
    retries = Counter(r["key"] for r in rows)
    credits = Counter(r["key"] for r in rows if r["complete"])
    verify(
        set(retries) == set(missing) and all(credits[k] == TARGET for k in missing),
        "retest coverage",
    )
    result = {}
    for key, deficit in sorted(missing.items()):
        if key == "v2/live1":
            change = "later v2 test driver"
        elif key.startswith("v11/pilots/"):
            change = "final v11 setup"
        elif key.startswith("v11/rechecks/"):
            change = "shutdown procedure"
        elif key.startswith("v14/missing/"):
            change = "restored geometry generator"
        else:
            verify(key.startswith(("v14/high/", "v14/full/")), "unknown repair")
            change = "camera startup subscriptions"
        result[key] = dict(
            original_attempts=attempts[key],
            original_completed=TARGET - deficit,
            original_unresolved=deficit,
            change=change,
            revised_attempts=retries[key],
            revised_completed=credits[key],
        )
    return result


def report():
    access = audit(BASE / "access", access=True)
    renderer = audit(BASE / "renderer", partial=True, renderer=True)
    attempts = Counter(r["name"] for r in renderer["attempts"])
    for key, _ in render_load_v15.scenarios():
        verify(
            renderer["counts"].get(key, 0) == TARGET or attempts[key] == LIMIT,
            "unfinished renderer series",
        )
    seen = set()
    for group in ("access", "renderer"):
        for row in (access if group == "access" else renderer)["attempts"]:
            d = load(BASE / group / row["file"])
            if d.get("cases"):
                start = d["cases"][0]["begin"]
                verify(start not in seen, "duplicate attempt")
                seen.add(start)
                row["control_reason"] = d["cases"][0]["reason"]
    retests = [
        json.loads(line)
        for line in (BASE / "retests/attempts.jsonl").read_text().splitlines()
    ]
    history = json.loads((BASE / "repeats.json").read_text())
    return dict(
        access=access, renderer=renderer, unresolved=crosswalk(history, retests)
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    data = report()
    if args.check:
        verify(
            data == json.loads((BASE / "cell.json").read_text()), "cell ledger mismatch"
        )
        for group in ("access", "renderer"):
            rows = data[group]["attempts"]
            done = [r for r in rows if r["complete"]]
            print(
                f"{group} — {len(done)}/{len(rows)} credited, "
                f"{sum(r['starts'] for r in done)} unsafe starts in credited exposures, "
                f"repeat target met = {data[group]['ready']}"
            )
    else:
        print(json.dumps(data, indent=2, allow_nan=False))
