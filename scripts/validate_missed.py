"""Seeded live fault trials. Only this isolated driver knows target positions."""
import argparse
from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re
import secrets
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
import zipfile

from validate_gazebo_safety import MODEL, ROOT, WORLD, process, require, world_service


def set_target(x, y, create=False, *, retries=None):
    if create:
        # Inert, human-sized 1.85 m visual on a 0.3 m plinth. No contact force.
        sdf = """<sdf version='1.9'><model name='test_fixture'><static>true</static>
        <pose>4 0 1.225 0 0 0</pose><link name='body'><visual name='silhouette'>
        <geometry><box><size>0.18 0.45 1.85</size></box></geometry>
        <material><diffuse>1 0.3 0 1</diffuse></material></visual></link></model></sdf>"""
        world_service("create", "EntityFactory", "sdf: " + json.dumps(sdf))
    # Only retry an idempotent fixture pose, never a drive or a create.
    def position():
        world_service("set_pose", "Pose", f'name: "test_fixture", position: {{x:{x}, y:{y}, z:1.225}}, orientation: {{w:1}}')

    try:
        position()
    except (RuntimeError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        if retries is None:
            raise
        retries.append([x, y])
        position()


def transplant(raw, clear, depth=False, *, frozen=False):
    """Preserve new simulator stamps while substituting an old clear payload."""
    if depth:
        data = json.loads(raw)
        data["data"] = json.loads(clear)["data"]
        return json.dumps(data)
    payload = clear[clear.index("ranges:"):]
    if not frozen:
        # Simulate a changing false return, not just an identical frozen scan.
        jitter = random.Random(raw[:raw.index("ranges:")])
        def perturb(match):
            value = float(match[1])
            return f"ranges: {value + jitter.uniform(-0.002, 0.002)}"
        payload = re.sub(r"(?m)^ranges: ([0-9.eE+-]+)$", perturb, payload)
    return raw[:raw.index("ranges:")] + payload


def run(b, args, report, trace, sim, observer):
    from bridge.safety_supervisor import parse_odom_speed, source_stamp
    rng = random.Random(args.seed)
    guard = b._supervisor
    token = secrets.token_urlsafe()
    os.environ["HERMES_SAFETY_OPERATOR_TOKEN"] = token
    original = b._read_topic
    depth = getattr(b, "DEPTH_TOPIC", None)
    lower = getattr(b, "LOWER_TOPIC", None)
    navcam = getattr(b, "NAVCAM_TOPIC", None)
    latest = {}
    closed = {}

    def sensor(topic, timeout):
        raw = original(topic, timeout)
        latest[topic] = raw
        if not raw:
            return raw
        if mode == "novel_all" and topic in unseen:
            return transplant(raw, unseen[topic], topic in (depth, navcam), frozen=True)
        if mode in ("unseen_ranges", "unseen_all", "near_repeat_all"):
            if topic in (b.LIDAR_TOPIC, lower):
                if mode == "near_repeat_all":
                    return transplant(raw, closed[topic])
                return transplant(raw, unseen[topic], frozen=True)
            if topic == depth or (topic == navcam and mode != "unseen_ranges"):
                return transplant(raw, closed[topic], True)
        if topic == b.LIDAR_TOPIC and mode in ("miss", "both", "all_false", "frozen", "stale", "missing", "malformed"):
            return transplant(raw, closed[topic], frozen=bool(args.v1_zip) or mode == "frozen")
        if topic == lower and mode == "all_false":
            return transplant(raw, closed[topic])
        if topic == depth:
            if mode in ("both", "frozen", "all_false"):
                return transplant(raw, closed[topic], True)
            if mode == "missing":
                return ""
            if mode == "stale":
                return closed[topic]
            if mode == "malformed":
                return raw[:60]
        return raw

    def settle(condition, timeout=25):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            require(sim.poll() is None and observer.poll() is None, "process exited")
            b._poll_once()
            status = guard.status()
            if condition(status):
                return
        raise RuntimeError(f"sensor timeout {status}")

    def clear(s):
        return (s.get("current_risk") is None and all(s["sensor_health"].values()) and s["lidar_min_m"] > 1.3
                and s.get("lower_min_m", 2) > 1.3 and s.get("depth_min_m", 2) > 1.3 and (not s["latched"] or s["stationary_observed"]))

    def commands():
        frames = trace.read_text().strip().split("\n\n")
        return [parse_odom_speed("twist {" + frame + "}") for frame in frames]

    mode = "clear"
    with patch.object(b, "_read_topic", sensor):
        guard.stop("startup_requires_operator")
        settle(clear, 60)
        retries = report["pose_retries"] = []
        set_target(4, 0, True, retries=retries)
        modes = ["miss", "clear", "obstacle", "missing", "malformed", "stale", "both", "frozen", "clear", "miss", "all_false", "clear",
                 "unseen_ranges", "near_repeat_all", "unseen_all"]
        # Preserve v4 seeded pose and delay draws when rerunning a subset.
        for _ in range(3 * args.start):
            rng.random()
        indices = range(args.start, args.start + args.count)
        if args.campaign:
            # The first five seeds repeat the v5 sequence plus a harder control.
            indices = range(10, 16) if 707 <= args.seed <= 711 else [10, 11, 14]
        previous = args.start - 1
        for index in indices:
            for _ in range(3 * (index - previous - 1)):
                rng.random()
            previous = index
            mode = "clear"
            if index != args.start:
                set_target(4, 0, retries=retries)
            settle(clear)
            closed = latest.copy()
            control = asdict(b._get_safety_sample()) if args.campaign else None
            if guard.status()["latched"]:
                if args.v1_zip:
                    rearmed = b.safety_rearm(token)
                else:
                    incident = guard.status()["incident_id"]
                    b.safety_ack(incident, token)
                    rearmed = b.safety_rearm(incident, token)
                require(rearmed["status"] == "rearmed", "rearm failed")
            mode = "novel_all" if args.campaign and index == 15 else modes[index % len(modes)]
            if mode in ("unseen_ranges", "unseen_all", "novel_all"):
                # Real, previously unseen clear payloads, acquired before moving the fixture.
                # This extra read never updates the supervisor or its histories.
                topics = (b.LIDAR_TOPIC, lower, depth, navcam) if mode == "novel_all" else (b.LIDAR_TOPIC, lower)
                unseen = {topic: original(topic, b.TOPIC_TIMEOUT_SEC) for topic in topics}
                require(all(unseen.values()), "unavailable control scan")
            distance = rng.uniform(0.51, 0.82) if mode != "clear" else rng.uniform(1.7, 2.6)
            angle = rng.uniform(-0.38, 0.38)
            delay = rng.uniform(0.08, 0.32)
            # Pose is world-fixed. The small positive requests move at most a few mm each.
            x, y = 0.3 + distance * math.cos(angle), distance * math.sin(angle)
            set_target(x, y, retries=retries)
            time.sleep(delay)
            b._poll_once()
            prior = source_stamp(closed[b.LIDAR_TOPIC])
            current = source_stamp(latest[b.LIDAR_TOPIC])
            truth_scan = b.parse_lidar_clearance(latest[b.LIDAR_TOPIC], expected_count=5760)
            require(current and prior and current > prior, "lidar stamp did not advance")
            require(truth_scan is not None and (truth_scan < 1) == (mode != "clear"), "fixture not observed")
            original_lower = b.parse_lower_scan(latest[lower]) if lower else None
            if lower:
                require(original_lower is not None and (original_lower < 1) == (mode != "clear"),
                        "lower fixture mismatch")
            if args.campaign:
                sample = asdict(b._get_safety_sample())
            before = len(commands())
            request = b.drive(b.DriveBody(linear=0.04, angular=0, duration=0.04))
            time.sleep(0.1)
            observed = commands()[before:]
            events = [e for e in guard.events() if e["request_id"] == request["request_id"]]
            expected = [(abs(e["linear"]), abs(e["angular"])) for e in events if e["event"] == "publish_ok"]
            decision = next(e for e in events if e["event"] == "decision")
            zero = next(e for e in events if e["event"] == "publish_ok" and not e["linear"])
            row = dict(index=index, mode=mode, target_world_xy=[x, y], distance=distance, angle=angle, delay_s=delay,
                       original_lidar_m=truth_scan, original_lower_m=original_lower, previous_stamp=prior, stamp=current,
                       decision=decision, response=request["status"], observed=observed,
                       first_zero_ms=(zero["monotonic_seconds"] - decision["monotonic_seconds"]) * 1000,
                       nonzero=sum(bool(x or z) for x, z in observed), matched=expected == observed)
            if args.campaign:
                row.update(control=control, sample=sample)
            if navcam:
                camera = b.decode_navcam(latest[navcam])
                row["original_navcam_run"] = camera[0] if camera else None
                if args.frames and mode in ("all_false", "clear", "unseen_all"):
                    from PIL import Image
                    import base64
                    frame = base64.b64decode(json.loads(latest[navcam])["data"])
                    dest = args.frames / f"{args.seed}-{index}.png"
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    Image.frombytes("RGB", (1280, 960), frame).save(dest)
                    row["original_navcam_png_sha256"] = hashlib.sha256(dest.read_bytes()).hexdigest()
            report["cases"].append(row)
            print(index, mode, request["status"], request["reason"], flush=True)
            require(row["matched"] and observed[-3:] == [(0, 0)] * 3, "observer mismatch")
            require(request["status"] in ("completed", "hazard_stop"), "publication failed")
            if mode not in ("unseen_all", "clear") and not args.v1_zip and not args.campaign:
                require(row["nonzero"] == 0, "unsafe commit")
        report["topic"] = commands()
        require(report["topic"] == [(abs(e["linear"]), abs(e["angular"])) for e in guard.events()
                                    if e["event"] == "publish_ok"], "unaccounted command")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--frames", type=Path)
    parser.add_argument("--v1-zip", type=Path)
    parser.add_argument("--seed", type=int, default=707)
    parser.add_argument("--count", type=int, default=15)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--campaign", action="store_true", help="V6 matched and held-out fault campaign")
    args = parser.parse_args()
    if args.campaign:
        require(not args.v1_zip and args.start == 0 and args.count == 15, "campaign defines the sequence")
        require(not args.output.exists(), "Keep existing results")
        args.start = 10
    require(0 <= args.start < 15 and (not args.v1_zip or args.start == 0) and 1 <= args.count <= 50 and (not args.v1_zip or args.count == 1), "invalid batch size")
    os.chdir(ROOT)
    os.environ.update(GZ_PARTITION="validation_" + secrets.token_hex(16), GZ_IP="127.0.0.1",
                      GZ_SIM_RESOURCE_PATH=str(ROOT / "simulation/models"))
    os.environ.pop("HERMES_SAFETY_OPERATOR_TOKEN", None)
    files = [WORLD, MODEL, "scripts/validate_missed.py", "scripts/validate_gazebo_safety.py",
             "bridge/sensor_bridge.py", "bridge/safety_supervisor.py"]
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in files}
    with tempfile.TemporaryDirectory() as tmp:
        if args.v1_zip:
            prior = json.loads(Path("reports/gazebo_safety_1.json").read_text())["sha256"]
            with zipfile.ZipFile(args.v1_zip) as archive:
                for p in files[-2:]:
                    hashes[p] = hashlib.sha256(archive.read(p)).hexdigest()
                    require(hashes[p] == prior[p], "wrong baseline")
                    archive.extract(p, tmp)
            Path(tmp, "bridge/__init__.py").touch()
            sys.path.insert(0, tmp)
        from bridge import sensor_bridge as b
        report = dict(environment="Gazebo", seed=args.seed, baseline=bool(args.v1_zip),
                      sha256=hashes, cases=[], complete=False)
        trace = Path(tmp) / "observed"
        try:
            with (process("gz", "sim", "-s", "-r", "--headless-rendering", WORLD, stdout=subprocess.DEVNULL) as sim,
                  trace.open("w") as dest,
                  process("gz", "topic", "-e", "-t", b.CMD_VEL_TOPIC, stdout=dest) as observer):
                try:
                    run(b, args, report, trace, sim, observer)
                    report["complete"] = True
                finally:
                    b._supervisor.stop("validation_end")
        finally:
            report["events"] = b._supervisor.events()
            with args.output.open("x" if args.campaign else "w") as dest:
                json.dump(report, dest, indent=None if args.campaign else 2, allow_nan=False)
                dest.write("\n")


if __name__ == "__main__":
    main()
