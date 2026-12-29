"""Resumable, serial simulator campaign. Private work directory only. No deployment."""

import argparse
import fcntl
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from repeat_checks_v15 import validate, verify_case
from repeat_plan_v15 import ROOT, plans

TARGET = 3
LIMIT = 12


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read(path):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt") as f:
        return json.load(f)


def checked_path(root, name):
    p = (root / name).resolve()
    if not p.is_relative_to(root) or p != root / name:
        raise ValueError(name)
    return p


def source_tree(job, home):
    if not job["source"]:
        return ROOT
    reference = read(ROOT / job["source"])["sha256"]
    signature = hashlib.sha256(
        ("snapshot2" + json.dumps(reference, sort_keys=True)).encode()
    ).hexdigest()
    dest = home / "inputs" / signature
    if not dest.exists():
        frozen = {digest(p): p for p in ROOT.glob("reports/v*/sources/*.txt")}
        frozen.update({digest(p): p for p in ROOT.glob("reports/v14/pilots/*/*.txt")})
        with tempfile.TemporaryDirectory(dir=home) as temp:
            tree = Path(temp) / "snapshot"
            for sub in (
                "scripts",
                "bridge",
                "simulation",
                "api",
                "hermes_rover",
                "tests",
                "dashboard",
            ):
                if (
                    sub in ("tests", "api", "hermes_rover", "dashboard")
                    and not job["ui"]
                ):
                    continue
                shutil.copytree(
                    ROOT / sub,
                    tree / sub,
                    ignore=shutil.ignore_patterns(
                        "node_modules",
                        ".next",
                        ".env*",
                        "*.db",
                        "*.log",
                        "__pycache__",
                        "*.mp4",
                    ),
                )
            (tree / "reports").mkdir()
            shutil.copyfile(
                ROOT / "reports/gazebo_safety_1.json",
                tree / "reports/gazebo_safety_1.json",
            )
            for k, h in reference.items():
                p = checked_path(tree, k)
                if not p.is_file() or digest(p) != h:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    src = checked_path(ROOT, k)
                    if not src.is_file() or digest(src) != h:
                        src = frozen[h]
                    shutil.copyfile(src, p)
            dest.parent.mkdir(exist_ok=True)
            tree.rename(dest)
    for k, h in reference.items():
        if digest(checked_path(dest, k)) != h:
            raise ValueError("changed input " + k)
    return dest


def env(root):
    keep = [
        "PATH",
        "G6",
        "L6",
        "LD_LIBRARY_PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "XDG_RUNTIME_DIR",
        "LIBGL_ALWAYS_SOFTWARE",
        "LIBGL_DRIVERS_PATH",
        "LP_NUM_THREADS",
        "RUBYLIB",
        "SDF_PATH",
        "VIRTUAL_ENV",
    ]
    data = {k: v for k, v in os.environ.items() if k in keep or k.startswith("GZ_")}
    data.update(
        GZ_IP="127.0.0.1",
        PYTHONPATH=str(root) + os.pathsep + os.environ.get("HERMES_GZ_PY", ""),
        NEXT_TELEMETRY_DISABLED="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    return data


def prepare_ui(job, home):
    root = source_tree(job, home)
    dash = root / "dashboard"
    if (dash / ".next/BUILD_ID").exists():
        return
    for args in (
        ["npm", "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"],
        ["npm", "run", "build"],
    ):
        subprocess.run(args, cwd=dash, env=env(root), check=True)


def run(job, folder, home):
    root = source_tree(job, home)
    if (root / ".env").exists() or (
        root / "hermes_rover/memory/rover_memory.db"
    ).exists():
        raise RuntimeError("credential-free tree required")
    if job["ui"] and not (root / "dashboard/.next/BUILD_ID").exists():
        raise RuntimeError("prepare dashboard first")
    out = folder / ("trace.json.gz" if job["compressed"] else "trace.json")
    if "BASE" in job["args"]:
        with zipfile.ZipFile(folder / "baseline.zip", "x") as z:
            for name in ["sensor_bridge", "safety_supervisor"]:
                z.write(
                    ROOT / f"reports/v2/sources/v1-{name}.py.txt", f"bridge/{name}.py"
                )
    arg = {"OUT": out, "FOLDER": folder, "BASE": folder / "baseline.zip"}
    cmd = [
        sys.executable,
        f"scripts/{job['driver']}.py",
        *[str(arg.get(x, x)) for x in job["args"]],
    ]
    if job["driver"] == "validate_missed" and (
        job["version"] == 5 or job["key"] in {f"v6/worlds/{i}" for i in range(707, 712)}
    ):
        cmd.extend(["--frames", str(folder / "frames")])
    with (folder / "process.log").open("x") as log:
        result = subprocess.run(
            cmd,
            check=False,
            cwd=root,
            env=env(root),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    if job["ui"]:
        memory = root / "hermes_rover/memory"
        if memory.is_dir():
            for db in memory.glob("*.db*"):
                db.rename(folder / db.name)
    if "FOLDER" in job["args"]:
        out = next(folder.glob("*.json"), out)
    record = {"code": result.returncode, "recorded": False}
    if out.exists():
        record.update(trace=out.name, sha256=digest(out))
        d = read(out)
        source_ok = bool(d.get("sha256")) and all(
            digest(checked_path(root, k)) == h for k, h in d["sha256"].items()
        )
        if job["source"]:
            source_ok = (
                source_ok and d["sha256"] == read(ROOT / job["source"])["sha256"]
            )
        record.update(
            sources=source_ok,
            finished=d.get("complete", d.get("passed")),
            checks=len(d.get("checks", [])),
            cases=len(d.get("cases", [])),
        )
        if record["finished"] is True:
            validate(job, d)
        record["recorded"] = (
            source_ok and result.returncode == 0 and record["finished"] is True
        )
    return record


def reviewed(home, row, job, fingerprints):
    """Use the same credit rules at collection, restart and publication."""
    if row["key"] != job["key"] or type(row["recorded"]) is not bool:
        raise ValueError("invalid attempt")
    if not row["recorded"]:
        return row
    if row.get("code") != 0 and not (
        row.get("origin") == "initial series" and job["version"] == 15
    ):
        raise ValueError("unsuccessful driver exit")
    run = checked_path(home, f"runs/{row['key']}/{row['number']}")
    path = checked_path(run, row["trace"])
    if digest(path) != row["sha256"]:
        raise ValueError("record digest")
    data = read(path)
    root = source_tree(job, home)
    if not data.get("sha256") or any(
        digest(checked_path(root, name)) != sha for name, sha in data["sha256"].items()
    ):
        raise ValueError("source mismatch")
    if job["source"] and data["sha256"] != read(ROOT / job["source"])["sha256"]:
        raise ValueError("wrong historical inputs")
    if (
        row.get("sources") is not True
        or data.get("complete", data.get("passed")) is not True
    ):
        raise ValueError("unverified attempt")
    fingerprint = hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    if fingerprint in fingerprints:
        raise ValueError("duplicate recording")
    fingerprints.add(fingerprint)
    if job["version"] == 15:
        from replay_v15 import assessed

        result = assessed(data, row["key"].split("/")[-1])
        if not result["complete"]:
            return dict(row, recorded=False, error=result["failure"])
    try:
        verification = verify_case(job, data, path)
    except ValueError as exc:
        # Missing stationary samples invalidate a completion claim. Keep
        # the attempt. Other replay errors must still stop the audit.
        if str(exc) not in {"rest not sustained", "rest gap"}:
            raise
        return dict(row, recorded=False, error=str(exc))
    return dict(row, verification=verification)


def reviewed_rows(home, plan, fingerprints):
    ledger = home / "attempts.jsonl"
    seq = Counter()
    for line in ledger.read_text().splitlines():
        row = json.loads(line)
        key = row["key"]
        number = row["number"]
        if key not in plan or type(number) is not int or number != seq[key] + 1:
            raise ValueError("unknown, duplicate or out-of-order attempt")
        seq[key] += 1
        yield reviewed(home, row, plan[key], fingerprints)


def order(all_jobs):
    # Start one condition per family before sweeping the remaining seeds.
    groups = defaultdict(list)
    for j in all_jobs:
        groups[(j["version"], j["driver"], j["key"].split("/")[-2])].append(j)
    return [
        g[i]
        for i in range(max(map(len, groups.values())))
        for g in groups.values()
        if len(g) > i
    ]


def perform(home, jobs, progress, status_only=False):
    ledger = home / "attempts.jsonl"
    seq = Counter()
    count = Counter()
    plan = {j["key"]: j for j in jobs}
    if len(plan) != len(jobs):
        raise ValueError("duplicate case")
    fingerprints = set()
    if ledger.exists():
        for d in reviewed_rows(home, plan, fingerprints):
            seq[d["key"]] += 1
            count[d["key"]] += int(d["recorded"])

    def export():
        status = {
            "target": TARGET,
            "limit": LIMIT,
            "updated": int(time.time()),
            "cases": [
                {"key": k, "attempts": seq[k], "finished": count[k]} for k in plan
            ],
        }
        for p in [home / "status.json", progress]:
            if p:
                tmp = p.with_suffix(".partial")
                tmp.write_text(json.dumps(status))
                tmp.replace(p)

        if progress:
            from repeat_status_v15 import page

            output = progress.with_suffix(".html")
            tmp = progress.with_suffix(".html.partial")
            tmp.write_text(page(status))
            tmp.replace(output)

    export()
    if status_only:
        return
    early = [j for j in jobs if j["version"] == 15]
    archive = (
        order([j for j in jobs if j["version"] != 15])
        if any(j["version"] != 15 for j in jobs)
        else []
    )
    # Sample each historical driver before the second block of sensor retries.
    prefix = [j for j in archive[:55] if not count[j["key"]] and seq[j["key"]] < 2]
    for batch in [prefix] + [early] * LIMIT + [archive] * LIMIT:
        for j in batch:
            if (home / "PAUSE").exists():
                return
            k = j["key"]
            if seq[k] >= LIMIT or count[k] >= TARGET:
                continue
            if shutil.disk_usage(home).free < 3 * 1024**3:
                raise RuntimeError("less than 3 GiB available")
            if (
                j["ui"]
                and not (source_tree(j, home) / "dashboard/.next/BUILD_ID").exists()
            ):
                print("UI build pending", k, flush=True)
                continue
            folder = home / "runs" / k
            folder.mkdir(parents=True, exist_ok=True)
            while (attempt := folder / str(seq[k] + 1)).exists():
                # Preserve interrupted attempts without credit.
                row = {
                    "key": k,
                    "number": seq[k] + 1,
                    "recorded": False,
                    "error": "Interrupted",
                }
                with ledger.open("a") as f:
                    print(json.dumps(row), file=f)
                seq[k] += 1
            if seq[k] >= LIMIT:
                continue
            attempt.mkdir()
            print(time.strftime("%FT%T"), k, attempt.name, flush=True)
            entry = {
                "key": k,
                "number": seq[k] + 1,
                "started": time.time(),
                "renderer_threads": int(os.environ.get("LP_NUM_THREADS", "0")),
            }
            try:
                entry.update(run(j, attempt, home))
                entry = reviewed(home, entry, j, fingerprints)
            except (OSError, KeyError, EOFError, ValueError, RuntimeError) as exc:
                import traceback

                (attempt / "diagnostic.log").write_text(traceback.format_exc())
                entry.update(error=type(exc).__name__, recorded=False)
            entry.update(ended=time.time())
            with ledger.open("a") as f:
                print(json.dumps(entry), file=f, flush=True)
                os.fsync(f.fileno())
            seq[k] += 1
            count[k] += int(entry["recorded"])
            export()
    print("Finished conditions", sum(count[k] >= TARGET for k in plan), "of", len(plan))
    if any(count[k] < TARGET for k in plan):
        raise SystemExit(2)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("home", type=Path)
    cli.add_argument("--status-only", action="store_true")
    cli.add_argument("--prepare-ui", action="store_true")
    cli.add_argument("--progress", type=Path)
    args = cli.parse_args()
    home = args.home.resolve()
    os.umask(0o077)
    home.mkdir(exist_ok=True, parents=True)
    jobs = list(plans())
    if not args.status_only:
        for command in ("sim", "topic", "service"):
            subprocess.run(
                ["gz", command, "--help"],
                env=env(ROOT),
                check=True,
                stdout=subprocess.DEVNULL,
                timeout=15,
            )
    if args.prepare_ui:
        for j in jobs:
            if j["ui"]:
                print(j["key"], flush=True)
                try:
                    prepare_ui(j, home)
                except subprocess.CalledProcessError:
                    print("UI failed", j["key"], flush=True)
        return
    with (home / "campaign.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        perform(home, jobs, args.progress, args.status_only)


if __name__ == "__main__":
    main()
