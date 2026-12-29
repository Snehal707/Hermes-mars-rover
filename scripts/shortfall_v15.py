"""Inspect incomplete historical sequences without awarding extra completion credit."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lockouts_v15 import signature
from repeat_v15 import ROOT, checked_path, digest, read, plans, validate
from scripts.replay_v11 import inspect_partial
from scripts.replay_v14 import evaluate, verify

BASE = ROOT / "reports/v15"


def originals():
    data = read(BASE / "repeats.json")
    short = data["summary"]["shortfall"]
    rows = [r for r in data["rows"] if r["key"] in short]
    verify(
        len(short) == 18
        and Counter(r["key"] for r in rows) == Counter({k: 12 for k in short}),
        "historical roster",
    )
    return rows


def inspect(home):
    jobs = {j["key"]: j for j in plans()}
    result = []
    seen = set()
    for rec in originals():
        key = rec["key"]
        j = jobs[key]
        name = "trace.json.gz" if j["compressed"] else "trace.json"
        p = checked_path(home, f"runs/{key}/{rec['number']}/{name}")
        verify(digest(p) == rec["sha256"], "archived attempt changed")
        d = read(p)
        sha = hashlib.sha256(
            json.dumps(d, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        verify(sha not in seen, "duplicate historical attempt")
        seen.add(sha)
        verify(d.get("sha256"), "source provenance")
        if j["source"]:
            verify(
                d["sha256"] == read(ROOT / j["source"])["sha256"],
                "wrong source snapshot",
            )
        else:
            verify(
                all(digest(checked_path(ROOT, k)) == v for k, v in d["sha256"].items()),
                "source mismatch",
            )
        validate(j, d)
        done = d.get("complete", d.get("passed"))
        verify(done is rec["recorded"], "unexpected original status")
        row = dict(key=key, number=rec["number"], sha256=rec["sha256"], recorded=done)
        result.append(row)
        if done:
            row["finding"] = "original credit"
        elif key.startswith(("v2/", "v14/missing/")):
            row["finding"] = signature(j, d) or "inconclusive"
        elif key.startswith("v11/"):
            partial = inspect_partial(d, name)
            row.update(
                finding="partial output stream",
                starts=partial["starts"],
                last_zero=partial["last_zero"],
                statuses=partial["statuses"],
            )
        elif len(d["cases"]) == 1 and d["cases"][0]["name"] == "clear":
            row["finding"] = "clear control failed"
        else:
            try:
                items = evaluate(d)["items"]
            except ValueError as exc:
                if str(exc) not in {
                    "rest gap",
                    "rest not sustained",
                    "unverified depth frame",
                    "wrong requests",
                }:
                    raise
                raw = [
                    v
                    for c in d["cases"]
                    if c["name"] == "invisible"
                    for t, v, _ in d["output"]
                    if c["begin"] <= t <= c["end"] and v > 0
                ]
                row.update(
                    finding="stream unverified",
                    error=str(exc),
                    observed_forward_mps=raw,
                )
                continue
            exposure = [i for i in items if i["case"] == "exposure"]
            if d["mode"] == "invisible":
                verify(
                    len(exposure) == 1
                    and items[0]["case"] == "clear"
                    and items[0]["status"] == "completed",
                    "missing exposure control",
                )
                e = exposure[0]
                row.update(
                    finding="partial exposure",
                    starts=e["starts"],
                    travel_mm=e["forward_mm"],
                )
            else:
                verify(
                    key == "v14/full/tag_rover_loss" and len(items) == 1,
                    "unexpected partial",
                )
                row.update(finding="partial tag loss", status=items[0]["status"])
    return result


def summarize(rows):
    expected = originals()
    verify(len(rows) == len(expected), "shortfall count")
    for row, r in zip(rows, expected):
        verify(
            all(row[k] == r[k] for k in ("key", "number", "sha256", "recorded")),
            "credit or identity changed",
        )
        verify(
            (row["finding"] == "original credit") is row["recorded"],
            "reclassified attempt",
        )
    counts = Counter(r["finding"] for r in rows)
    exposures = [r for r in rows if r["finding"] == "partial exposure"]
    per_key = {}
    for k in sorted({r["key"] for r in exposures}):
        group = [r for r in exposures if r["key"] == k]
        verify(
            all(type(r["starts"]) is int and r["starts"] in (0, 1) for r in group),
            "start count",
        )
        per_key[k] = {"traces": len(group), "starts": sum(r["starts"] for r in group)}
    return dict(findings=dict(counts), partial_exposures=per_key, additional_credits=0)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--campaign", type=Path)
    mode.add_argument("--check", action="store_true")
    args = cli.parse_args()
    if args.check:
        d = read(BASE / "shortfall.json")
        verify(inspect(BASE / "shortfall") == d["rows"], "shortfall replay mismatch")
        verify(summarize(d["rows"]) == d["summary"], "shortfall ledger changed")
        print(
            "Historical shortfalls reconciled across 216 attempts. Zero credits added."
        )
    else:
        rows = inspect(args.campaign.resolve())
        print(
            json.dumps(
                dict(rows=rows, summary=summarize(rows)), indent=2, allow_nan=False
            )
        )
