"""Predeclared repairs for the 18 exhausted conditions. Separate denominators."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from primed_v15 import SIZES
from repeat_v15 import ROOT, checked_path, digest, env, plans, read, source_tree

from scripts import replay_v11, replay_v14, tagged_v14, world_v14
from scripts.repeat_checks_v15 import validate
from scripts.score_evidence import check_live, verify

TARGET = 3
MAX_ATTEMPTS = 6
KEYS = (
    "v2/live1",
    "v11/pilots/a-vacuum_offset",
    "v11/pilots/b-rover_offset",
    "v11/rechecks/vacuum-approach-6-25",
    "v14/high/pair_rover_optical_14",
    "v14/missing/pair_rover_optical_14",
    "v14/missing/pair_vacuum_optical_14",
    "v14/full/pair_rover_both_missing_13",
    "v14/full/pair_rover_both_missing_14",
    "v14/full/pair_rover_collision_13",
    "v14/full/pair_rover_collision_14",
    "v14/full/pair_rover_low_shifted_13",
    "v14/full/pair_rover_low_shifted_14",
    "v14/full/pair_rover_optical_13",
    "v14/full/pair_rover_visible_13",
    "v14/full/pair_rover_visible_14",
    "v14/full/tag_rover_both_missing",
    "v14/full/tag_rover_loss",
)


def jobs():
    plan = {j["key"]: j for j in plans()}
    for key in KEYS:
        j = plan[key].copy()
        if j["version"] == 2:
            j["source"] = plan["v2/live2"]["source"]
        elif j["version"] == 11:
            j["source"] = None
        else:
            if "/missing/" in key:
                j["source"] = j["source"].replace("/missing/", "/high/")
            if j["args"][1].startswith(("pair_rover_", "tag_rover_")):
                j["driver"] = "primed_v15"
        yield j


def label(job, n):
    return (
        job["key"].replace("/", "_")
        + f"-{n}.json"
        + (".gz" if job["compressed"] else "")
    )


def camera_check(d, job):
    name = job["args"][1]
    spec = tagged_v14 if name.startswith("tag_") else world_v14
    cfg = dict(dict(spec.scenarios())[name], name=name)
    verify(
        d["environment"] == "Gazebo" and all(d[k] == v for k, v in cfg.items()),
        "wrong scenario",
    )
    verify(
        not d.get("compact") and not d.get("extended"),
        "unexpected reduced configuration",
    )
    if job["source"]:
        reference = read(ROOT / job["source"])
        files = dict(reference["sha256"])
        hashes = reference["world_sha256"], reference["model_sha256"]
    else:
        files = {p: digest(ROOT / p) for p in spec.SOURCES}
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            hashes = (
                digest(spec.world(folder, cfg)),
                digest(folder / "perseverance/model.sdf"),
            )
    if cfg["profile"] == "rover":
        driver = "scripts/primed_v15.py"
        if d.get("startup_depth") is not True:
            driver = "reports/v15/pilots/pre_depth.py.txt"
        files["scripts/primed_v15.py"] = digest(ROOT / driver)
        verify(d["primed"] is True, "missing startup check")
        if d["complete"]:
            frames = d["startup_frames"]
            verify(frames.keys() == SIZES.keys(), "missing camera")
            for k, (x, y, b) in SIZES.items():
                verify(
                    frames[k][:2] == [x, y]
                    and len(frames[k]) == 3
                    and re.fullmatch("[0-9a-f]{64}", frames[k][2]),
                    "frame receipt",
                )
    verify(d["sha256"] == files, "wrong Gazebo sources")
    verify((d["world_sha256"], d["model_sha256"]) == hashes, "changed scene")


def review(job, path, code):
    d = read(path)
    done = d.get("complete", d.get("passed"))
    verify(type(done) is bool and (code == 0) == done, "exit/record mismatch")
    if job["version"] == 14:
        camera_check(d, job)
    elif job["version"] == 11:
        validate(job, d)
        replay_v11.provenance(
            d, tuple(d[k] for k in ("profile", "mode", "speed", "brake", "seed"))
        )
    else:
        verify(
            d["sha256"] == read(ROOT / job["source"])["sha256"], "wrong live sources"
        )
    result = {
        "key": job["key"],
        "file": path.name,
        "code": code,
        "sha256": digest(path),
        "complete": False,
    }
    if not done:
        return dict(
            result, failure=d.get("category") or d.get("failure") or "driver incomplete"
        )
    try:
        if job["version"] == 14:
            items = replay_v14.evaluate(d)["items"]
            result.update(
                cases=[
                    {k: c.get(k) for k in ("case", "status", "starts", "reason")}
                    for c in items
                ]
            )
        elif job["version"] == 11:
            replay_v11.trial(d)
            result.update(
                cases=[
                    {k: c.get(k) for k in ("name", "status", "reason")}
                    for c in d["cases"]
                ]
            )
        else:
            result.update(live=check_live(d))
    except ValueError as exc:
        if str(exc) not in ("rest gap", "rest not sustained", "unverified depth frame"):
            raise
        return dict(result, failure=str(exc))
    return dict(result, complete=True)


def audit(folder, partial=False):
    plan = {j["key"]: j for j in jobs()}
    counts = Counter()
    attempts = Counter()
    seen = set()
    rows = []
    ledger = folder / "attempts.jsonl"
    for line in ledger.read_text().splitlines() if ledger.exists() else []:
        row = json.loads(line)
        job = plan[row["key"]]
        k = job["key"]
        attempts[k] += 1
        verify(counts[k] < TARGET and attempts[k] <= MAX_ATTEMPTS, "unexpected retry")
        path = checked_path(folder, label(job, attempts[k]))
        verify(row == review(job, path, row["code"]), "changed attempt")
        data = read(path)
        if row["complete"]:
            signature = hashlib.sha256(
                json.dumps(data, sort_keys=True).encode()
            ).digest()
            verify(signature not in seen, "duplicate run")
            seen.add(signature)
            counts[k] += 1
        rows.append(row)
    verify(
        {p.name for p in folder.iterdir() if p != ledger} == {r["file"] for r in rows},
        "trace set mismatch",
    )
    ready = all(counts[k] == TARGET for k in plan)
    verify(ready or partial, "unresolved supplemental conditions")
    return {"ready": ready, "attempts": rows, "credits": dict(counts)}


def collect(home):
    folder = home / "traces"
    logs = home / "logs"
    folder.mkdir(exist_ok=True)
    logs.mkdir(exist_ok=True)
    rows = audit(folder, True)["attempts"]
    recorded = Counter(r["key"] for r in rows if r["complete"])
    seq = Counter(r["key"] for r in rows)
    plan = list(jobs())
    for _ in range(MAX_ATTEMPTS):
        for job in plan:
            if (home / "PAUSE").exists():
                return
            key = job["key"]
            if recorded[key] >= TARGET or seq[key] >= MAX_ATTEMPTS:
                continue
            inputs = home / "with-depth"
            inputs.mkdir(exist_ok=True)
            root = source_tree(job, inputs)
            if (root / ".env").exists() or (
                root / "hermes_rover/memory/rover_memory.db"
            ).exists():
                raise RuntimeError("clean tree required")
            seq[key] += 1
            path = folder / label(job, seq[key])
            verify(not path.exists(), "attempt exists")
            args = [str(path) if a == "OUT" else a for a in job["args"]]
            print("Starting", path.name, flush=True)
            with (logs / (path.name + ".log")).open("xb") as log:
                p = subprocess.run(
                    [sys.executable, f"scripts/{job['driver']}.py", *args],
                    check=False,
                    env=env(root),
                    cwd=root,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
            row = review(job, path, p.returncode)
            with (folder / "attempts.jsonl").open("a") as out:
                print(json.dumps(row, allow_nan=False), file=out, flush=True)
                os.fsync(out.fileno())
            recorded[key] += int(row["complete"])
            print(
                "Credited", sum(recorded.values()), row.get("failure", ""), flush=True
            )
    audit(folder)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--collect", type=Path)
    cli.add_argument("--folder", type=Path, default=ROOT / "reports/v15/retests")
    cli.add_argument("--partial", action="store_true")
    args = cli.parse_args()
    if args.collect:
        os.umask(0o077)
        home = args.collect.resolve()
        home.mkdir(parents=True, exist_ok=True)
        with (home / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            collect(home)
    else:
        result = audit(args.folder.resolve(), args.partial)
        print(
            len(result["attempts"]),
            "launches",
            sum(result["credits"].values()),
            "credits",
            result["ready"],
        )
