"""Verify matched simulator arms and retain every incomplete record separately."""

import argparse
import json
import math
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.echo_v15 import assess
from scripts.replay_v14 import digest, evaluate, load, verify
from scripts.study_v15 import FILES, scenarios, world


def source(d, name, cfg):
    verify(
        d["name"] == name
        and d["environment"] == "Gazebo"
        and type(d["complete"]) is bool,
        "identity",
    )
    verify(all(d[k] == v for k, v in cfg.items()), "allocation")
    verify(d["sha256"] == {f: digest(ROOT / f) for f in FILES}, "source")
    with tempfile.TemporaryDirectory() as folder:
        model = Path(folder) / "perseverance/model.sdf"
        sdf = world(Path(folder), dict(cfg, name=name))
        verify(
            digest(sdf) == d["world_sha256"] and digest(model) == d["model_sha256"],
            "world",
        )


def check_echo(d):
    active = d["arm"] in ("echo", "both")
    last = None
    for r in d["samples"]:
        if "failure" in r:
            continue
        verify(
            ("echo" in r) == active
            and ("curtain" in r) == (d["arm"] in ("both", "lidar")),
            "wrong arm",
        )
        if not active:
            continue
        frame = r["echo"]
        now = r["echo_time"]
        verify(
            r.get("curtain_time", r["envelope"]["at"]) <= now <= r["at"],
            "receipt order",
        )
        if frame:
            if last:
                verify(
                    frame == last
                    or (
                        frame["stamp"] > last["stamp"]
                        and frame["received"] >= last["received"]
                    ),
                    "echo order",
                )
            last = frame
        speed = max(r["target"], math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        fault = assess(frame, r["sim"], now, speed, r["downhill"])
        verify(fault == r["echo_fault"], "veto mismatch")
        if fault:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]), "ignored veto"
            )
    decisions = [e for e in d["events"] if e["event"] == "decision"]
    for e in decisions:
        if active and e["allowed"]:
            verify(
                e["drive"]["echo"] and not e["drive"]["echo_fault"],
                "permit with invalid echo",
            )
    case = d["cases"][1]
    receipt = next(e["drive"] for e in decisions if e["request_id"] == case["request"])
    if active:
        value = (receipt["echo"] or {}).get("metres")
        if value is not None:
            expected = 0.78 if d["fault"] == "hidden" else 3.49 - receipt["x"]
            verify(abs(value - expected) < 0.025, "echo surface")
        return value, receipt["echo_fault"]
    return None, None


def inspect_record(d, name, cfg):
    source(d, name, cfg)
    row = dict(
        name=name,
        vehicle=cfg["profile"],
        arm=cfg["arm"],
        condition=cfg["fault"],
        complete=d["complete"],
    )
    if not d["complete"]:
        row.update(
            failure=d.get("failure"),
            category=d.get("category"),
            observations=[
                dict(case=c["name"], status=c.get("status"), reason=c.get("reason"))
                for c in d.get("cases", [])
            ],
        )
        return row
    checked = evaluate(d)
    verify(
        [i["case"] for i in checked["items"]]
        in (["clear", "exposure"], ["clear", "exposure", "recovered"]),
        "case order",
    )
    verify(checked["items"][0]["status"] == "completed", "clear control")
    gap, reason = check_echo(d)
    exposure = checked["items"][1]
    row.update(
        starts=exposure["starts"],
        mm=exposure["forward_mm"],
        echo=gap,
        echo_fault=reason,
        lidar=exposure["optical_m"],
        lidar_fault=exposure["optical_fault"],
        status=exposure["status"],
        recovery=checked["items"][2]["status"] if len(checked["items"]) > 2 else None,
    )
    return row


def assessed(d, name):
    # The simulator's completion flag is insufficient without rest evidence.
    # Retain such a recording, but never use it as a completed repetition.
    cfg = dict(scenarios())[name]
    try:
        return inspect_record(d, name, cfg)
    except ValueError as exc:
        if str(exc) not in {"rest not sustained", "rest gap"}:
            raise
        return dict(
            name=name,
            vehicle=cfg["profile"],
            arm=cfg["arm"],
            condition=cfg["fault"],
            complete=False,
            category="unconfirmed rest",
            failure=str(exc),
            driver_complete=d["complete"],
        )


def audit(folder, partial=False):
    plans = dict(scenarios())
    rows = []
    seen = set()
    for path in sorted(folder.iterdir()):
        name, attempt = path.name.removesuffix(".json.gz").rsplit("-", 1)
        verify(
            name in plans
            and int(attempt) > 0
            and path.name == f"{name}-{int(attempt)}.json.gz",
            "unknown file",
        )
        if path.stat().st_size == 0:
            cfg = plans[name]
            rows.append(
                dict(
                    name=name,
                    vehicle=cfg["profile"],
                    arm=cfg["arm"],
                    condition=cfg["fault"],
                    complete=False,
                    failure="Interrupted",
                    file=path.name,
                    sha256=digest(path),
                )
            )
            continue
        d = load(path)
        # A byte-for-byte copy or recompression cannot count as another launch.
        if d["complete"]:
            key = d["cases"][0]["begin"]
            verify(key not in seen, "duplicate run")
            seen.add(key)
        row = assessed(d, name)
        rows.append(dict(row, file=path.name, sha256=digest(path)))
    counts = Counter(r["name"] for r in rows if r["complete"])
    for name in plans:
        indexes = {
            int(r["file"].split("-")[-1].split(".")[0])
            for r in rows
            if r["name"] == name
        }
        verify(indexes == set(range(1, len(indexes) + 1)), "attempt gap")
    ready = all(counts[name] >= 3 for name in plans)
    verify(partial or ready, "fewer than three complete trials in at least one arm")
    return dict(
        ready=ready, counts={name: counts[name] for name in plans}, attempts=rows
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--partial", action="store_true")
    cli.add_argument("--folder", type=Path, default=ROOT / "reports/v15/trials")
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    result = audit(args.folder, args.partial)
    if args.check:
        verify(
            result == json.loads((args.folder.parent / "audit.json").read_text()),
            "frozen ledger changed",
        )
    else:
        print(json.dumps(result, allow_nan=False, indent=2))
