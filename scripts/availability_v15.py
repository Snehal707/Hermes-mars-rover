"""Audit clear requests even when the experiment never reached its obstacle."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.geometry_v11 import FRESH
from bridge.guard_v7 import MAX_AGE
from scripts.replay_v15 import digest, load, verify


def describe_clear(d):
    if not d.get("cases"):
        return dict(outcome="no_clear_record")
    c = d["cases"][0]
    verify(c["name"] == "clear", "unexpected first request")
    if not all(k in c for k in ("request", "end", "status")):
        return dict(outcome="partial_clear_record")
    events = [e for e in d["events"] if e["request_id"] == c["request"]]
    verify(
        events
        and events[0]["event"] == "motion_requested"
        and events[-1]["event"] == "motion_finished"
        and c["begin"]
        <= events[0]["monotonic_seconds"]
        <= events[-1]["monotonic_seconds"]
        <= c["end"]
        and events[-1]["status"] == c["status"]
        and events[-1].get("reason") == c.get("reason"),
        "clear request mismatch",
    )
    observed = [(t, v, z) for t, v, z in d["output"] if c["begin"] <= t <= c["end"]]
    starts = [t for t, v, z in observed if v != 0 or z != 0]
    row = dict(outcome=c.get("reason") or c["status"], starts=len(starts))
    if c.get("reason") in ("witness_stale", "drive_feedback_stale"):
        denied = next(
            e
            for e in events
            if e["event"] == "decision"
            and not e["allowed"]
            and e.get("reason") == c["reason"]
        )
        at = denied["monotonic_seconds"]
        if c["reason"] == "witness_stale":
            w = denied["witness"]
            age = w["checked"] - w["latest"]["received"]
            limit = MAX_AGE
        else:
            # Event timestamp bounds age from above. The internal check runs
            # before logging, so the exact age at that check is unknown.
            age = at - denied["drive"]["at"]
            limit = FRESH
        verify(age > limit, "freshness discrepancy")
        row.update(age_ms=round(age * 1000, 3), limit_ms=limit * 1000)
        row["nonzero_after_decision"] = sum(t > at for t in starts)
        if starts:
            zeros = [t for t, v, z in observed if not v and not z and t > starts[0]]
            row["zero_after_start"] = bool(zeros)
    return row


def analyze(root):
    attempts = json.loads((root / "audit.json").read_text())["attempts"]
    rows = []
    for r in attempts:
        path = root / "trials" / r["file"]
        verify(digest(path) == r["sha256"], "trace digest")
        if not path.stat().st_size:
            verify(r.get("failure") == "Interrupted", "unexpected empty trace")
            metrics = dict(outcome="interrupted")
        else:
            metrics = describe_clear(load(path))
        rows.append(
            dict(
                vehicle=r["vehicle"], file=r["file"], credited=r["complete"], **metrics
            )
        )
    summary = {}
    for vehicle in ("rover", "vacuum"):
        cohort = [r for r in rows if r["vehicle"] == vehicle]
        summary[vehicle] = dict(
            attempts=len(cohort),
            credited=sum(r["credited"] for r in cohort),
            clear_outcomes=dict(Counter(r["outcome"] for r in cohort)),
        )
    return dict(summary=summary, attempts=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    folder = ROOT / "reports/v15"
    result = analyze(folder)
    if args.check:
        verify(
            result == json.loads((folder / "availability.json").read_text()),
            "availability ledger changed",
        )
    else:
        print(json.dumps(result, indent=2, allow_nan=False))
