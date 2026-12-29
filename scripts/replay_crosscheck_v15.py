"""Verify the supplemental disagreement experiment separately from the factorial study."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.crosscheck_v15 import discrepancy
from scripts.crosscheck_v15 import FILES, scenarios, world
from scripts.replay_v14 import (
    digest,
    load,
    verify,
    check_exposure,
    verify_case,
    validate_streams,
    optical,
)
from scripts.replay_v15 import check_echo


def comparisons(d):
    for r in d["samples"]:
        if "failure" in r:
            continue
        fault = discrepancy(r["gap"], r["echo"])
        verify(fault == r["comparison_fault"], "incorrect comparison")
        if fault:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]),
                "ignored comparison",
            )
    for event in d["events"]:
        if event["event"] == "decision" and event["allowed"]:
            drive = event["drive"]
            verify(not discrepancy(drive["gap"], drive["echo"]), "approved mismatch")


def inspect_trial(path, name):
    cfg = dict(scenarios())[name]
    d = load(path)
    verify(
        d["environment"] == "Gazebo"
        and type(d["complete"]) is bool
        and all(d[k] == v for k, v in cfg.items()),
        "wrong condition",
    )
    verify(d["sha256"] == {f: digest(ROOT / f) for f in FILES}, "source")
    with tempfile.TemporaryDirectory() as folder:
        sdf = world(Path(folder), cfg)
        verify(
            digest(sdf) == d["world_sha256"]
            and digest(Path(folder) / "perseverance/model.sdf") == d["model_sha256"],
            "world",
        )
    row = dict(name=name, file=path.name, sha256=digest(path), complete=False)
    if not d["complete"]:
        return dict(row, failure=d.get("category") or d.get("failure"))
    try:
        verify(
            [c["name"] for c in d["cases"]]
            in (["clear", "invisible"], ["clear", "invisible", "recovered"]),
            "case order",
        )
        optical(d)
        check_echo(d)
        comparisons(d)
        index, _ = validate_streams(d)
        clear, c, *rest = d["cases"]
        verify(verify_case(d, clear, index)["status"] == "completed", "nominal control")
        result = check_exposure(d, c, index, behind_screen=cfg["shift"] == 3.2)
        recovery = verify_case(d, rest[0], index)["status"] if rest else None
        decision = next(
            e
            for e in d["events"]
            if e["event"] == "decision" and e["request_id"] == c["request"]
        )
        r = decision["drive"]
        return dict(
            row,
            complete=True,
            begin=clear["begin"],
            starts=result["starts"],
            travel_mm=result["forward_mm"],
            gap_m=r["gap"],
            echo_m=(r["echo"] or {}).get("metres"),
            veto=r["risk"],
            recovery=recovery,
        )
    except ValueError as exc:
        if str(exc) not in {"rest not sustained", "rest gap"}:
            raise
        return dict(row, failure=str(exc))


def audit(folder, partial=False):
    rows = []
    seen = set()
    cfg = dict(scenarios())
    counts = Counter()
    seq = Counter()
    for path in sorted(
        folder.iterdir(),
        key=lambda p: (int(p.name.removesuffix(".json.gz").split("-")[-1]), p.name),
    ):
        name, _ = path.name.removesuffix(".json.gz").rsplit("-", 1)
        seq[name] += 1
        verify(
            name in cfg
            and path.name == f"{name}-{seq[name]}.json.gz"
            and not path.is_symlink(),
            "filename",
        )
        row = inspect_trial(path, name)
        if row["complete"]:
            verify(row["begin"] not in seen, "duplicate run")
            seen.add(row["begin"])
            counts[name] += 1
        rows.append(row)
    ready = all(counts[k] >= 3 for k in cfg)
    verify(ready or partial, "incomplete comparison series")
    return dict(ready=ready, counts=dict(counts), attempts=rows)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--folder", type=Path, default=ROOT / "reports/v15/comparison")
    cli.add_argument("--partial", action="store_true")
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    result = audit(args.folder, args.partial)
    if args.check:
        verify(
            result == json.loads((args.folder.parent / "comparison.json").read_text()),
            "audit changed",
        )
    else:
        print(json.dumps(result, indent=2, allow_nan=False))
