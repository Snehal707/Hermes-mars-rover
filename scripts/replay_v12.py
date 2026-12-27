"""Offline replay of v12 depth measurements and the separate v11 monitor campaign."""

import argparse
import base64
import gzip
import json
import math
from pathlib import Path
import statistics
import xml.etree.ElementTree as ET
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from bridge.adaptive_v12 import check, envelope
from bridge.confirmed_v11 import confirmed
from bridge.geometry_v11 import HULLS, required
from bridge.perception_v12 import Cloud, project
from scripts.replay import check_authorization
from scripts.replay_v7 import check_incidents
from scripts.replay_v8 import series
from scripts.replay_v11 import samples, check_rest, match, stationary
from scripts.score_evidence import verify
from scripts.stopping_v11 import SOURCES, digest
from scripts.world_v8 import plan, SEEDS
from scripts.world_v12 import config, scenarios, world
from scripts.world_v11 import generate
from scripts.campaign_v12 import REPEATS

FILES = SOURCES + [
    "scripts/loss_v11.py",
    "scripts/fixture_v12.py",
    "scripts/trial_v12.py",
    "scripts/world_v12.py",
    "bridge/perception_v12.py",
    "bridge/adaptive_v12.py",
    "bridge/server_v12.py",
]


def conditions(folder, d):
    # Reconstruct the historical v11 trial SDF without importing a live motor driver.
    path = generate(folder, "rover", brake=0.5, shift=0.0, visible=True)
    tree = ET.parse(path)
    scene = tree.find("world")
    item = scene.find("model[@name='floor']/link/collision")
    ode = ET.SubElement(ET.SubElement(ET.SubElement(item, "surface"), "friction"), "ode")
    for key in ("mu", "mu2"):
        ET.SubElement(ode, key).text = str(d["friction"])
    rgb = [str(round(v * d["light"], 5)) for v in (0.9, 0.7, 0.5)]
    scene.find("light/diffuse").text = " ".join(rgb + ["1"])
    x = 2.4 + d["distance"]
    scene.find("model[@name='test_fixture']/pose").text = f"{x} {d['offset']} 1.225 0 0 0"
    tree.write(path)
    return path


FOLDER = ROOT / "reports/v12"


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f, parse_constant=invalid)


def invalid(value):
    raise ValueError("Invalid JSON number " + value)


def source(d, group, name):
    loss = group == "loss"
    expected = dict(plan(int(name)), brake=0.5) if loss else config(name)
    verify(
        d["environment"] == "Gazebo" and all(d[k] == v for k, v in expected.items()),
        "configuration mismatch",
    )
    files = set(SOURCES + ["scripts/loss_v11.py"] if loss else FILES)
    verify(files == set(d["sha256"]), "unexpected source list")
    for filename in files:
        p = ROOT / filename
        verify(digest(p) == d["sha256"][filename], "source mismatch " + filename)
    with TemporaryDirectory() as t:
        folder = Path(t)
        scene = (conditions if loss else world)(folder, expected)
        verify(
            digest(scene) == d["world_sha256"]
            and digest(folder / "perseverance/model.sdf") == d["model_sha256"],
            "world mismatch",
        )


def latency(d, start, trigger, rows):
    before = [(t, v) for t, v, _ in d["output"] if start <= t <= trigger]
    after = [(t, v) for t, v, _ in d["output"] if t > trigger]
    verify(len(before) == 1 and before[0][1] > 0 and after and after[-1][1] == 0, "bad injection")
    zero = next(t for t, v in after if v == 0)
    moving = [
        r
        for r in rows
        if start <= r["received"] <= trigger
        and r["phase"] == "running"
        and r["vx"] > 0.002
        and min(r["wheels"]) > 0.002
    ]
    verify(moving and rows[-1]["zero"] >= trigger, "pre-empted intervention")
    rest = check_rest(rows, rows[-1]["zero"])
    verify(
        rest["received"] >= zero and all(stationary(r) for r in rows if r["seq"] >= rest["seq"]),
        "motion after recorded rest",
    )
    return dict(
        late=sum(v != 0 for _, v in after),
        zero_ms=round(1000 * (zero - trigger), 3),
        rest_ms=round(1000 * (rest["received"] - trigger), 3),
        travel_mm=round(1000 * (rest["x"] - moving[-1]["x"]), 3),
    )


def completion(d, finish, index, began):
    row = finish["drive"]
    match(row, index)
    verify(
        confirmed(row, finish["ticket"], began, finish["monotonic_seconds"], d["brake"]),
        "no correlated rest",
    )
    verify(
        any(
            r.get("request") == finish["ticket"]
            and r["phase"] == "running"
            and r["vx"] > 0.002
            and min(r["wheels"]) > 0.002
            for r in index.values()
        ),
        "no wheel motion",
    )


def loss_trial(d):
    index = samples(dict(d, profile="rover"))
    check_authorization(d)
    for stream in ("output", "monitor", "odom"):
        series(d[stream])
    verify(
        d["exitcode"] == -9
        and d["latched"]
        and d["status"] == "error"
        and d["reason"] == "zero_publish_failed"
        and d["control"] == "completed",
        "wrong bridge response",
    )
    speed = d["speed"]
    requests = [
        (e["linear"], e["angular"], e["duration"])
        for e in d["events"]
        if e["event"] == "motion_requested"
    ]
    verify(requests == [(speed, 0, 0.55), (speed, 0, 2.0)], "unplanned requests")
    verify(
        all(v in (0, speed) and w == 0 for k in ("monitor", "output") for t, v, w in d[k]),
        "velocity change",
    )
    finishes = [e for e in d["events"] if e["event"] == "motion_finished"]
    verify([e["status"] for e in finishes] == ["completed", "error"], "control and failure")
    completion(d, finishes[0], index, d["control_start"])
    start, kill = d["start"], d["kill"]
    verify(
        d["control_start"]
        < finishes[0]["monotonic_seconds"]
        < start
        < kill
        < finishes[1]["monotonic_seconds"],
        "inverted order",
    )
    first = [v for t, v, _ in d["output"] if d["control_start"] <= t < start]
    verify(first and first[0] == speed and len(first) > 1 and not any(first[1:]), "nominal drive")
    rows = [r for r in d["samples"] if r["at"] >= start]
    verify(
        any(
            r["received"] + d["delay_ms"] / 1000 <= kill
            and r.get("vx", 0) > 0.05
            and min(r["wheels"]) > 0.05
            for r in rows
        ),
        "timing before injection",
    )
    verify(rows[-1]["tripped"] and rows[-1]["phase"] == "rest", "missing interlock")
    attempts = sum(e["event"] == "publish_ok" and e["linear"] != 0 for e in d["events"])
    return dict(
        seed=d["seed"],
        speed=speed,
        receipts_missing=attempts - sum(v != 0 for _, v, _ in d["monitor"]),
        **latency(d, start, kill, rows),
    )


def frames(d):
    decoded = {}
    for key, raw in d["frames"].items():
        data = base64.b64decode(raw, validate=True)
        cloud = project(data, d["profile"], 1, 0.0)
        verify(key == cloud.digest, "raw depth hash")
        decoded[key] = cloud
    used, missing = set(), set()
    rows = d["samples"]
    last_stamp = 0
    for i, r in enumerate(rows):
        if i:
            prev = rows[i - 1]
            verify(
                r["seq"] > prev["seq"]
                and r["sim"] > prev["sim"]
                and prev["at"] <= r["at"] <= r["received"],
                "clock regression",
            )
        if "failure" in r:
            verify(r["risk"] == "geometry_unavailable", "silent physics failure")
            continue
        verify(len(r["wheels"]) == (6 if d["profile"] == "rover" else 2), "wheel count")
        if i and "x" in prev and prev["seq"] + 1 == r["seq"]:
            for axis in "xyz":
                v = (r[axis] - prev[axis]) / (r["sim"] - prev["sim"])
                verify(math.isclose(v, r["v" + axis], abs_tol=1e-9), "displacement mismatch")
        speed = max(r["target"], math.hypot(r["vx"], r["vy"]), *map(abs, r["wheels"]))
        verify(required(speed, d["brake"]) == r["limit"], "lowered v11 limit")
        cloud = Cloud(**r["cloud"]) if r["cloud"] else None
        if cloud:
            verify(last_stamp <= cloud.stamp, "depth regression")
            last_stamp = cloud.stamp
            original = decoded.get(cloud.digest)
            if original:
                verify(
                    cloud.floor == original.floor and tuple(cloud.strips) == original.strips,
                    "depth mismatch",
                )
                used.add(cloud.digest)
            else:
                missing.add(cloud.digest)
        at = r["envelope"]["at"]
        expected = envelope(cloud, at, r["sim"], speed, d["brake"])
        verify(at <= r["at"] and dict(expected, at=at) == r["envelope"], "envelope mismatch")
        fault = expected["fault"]
        if not fault and r["gap"] is not None and r["gap"] <= expected["limit"]:
            fault = "braking_boundary"
        verify(fault == r["adaptive_fault"], "veto mismatch")
        if fault and r["phase"] == "running":
            verify(r["tripped"], "unlatched running fault")
    verify(used == set(decoded), "unreferenced frames")
    verify(not missing, "unverified depth frame")
    return len(used), len(missing)


def verify_requests(d):
    """Keep attempted, refused and failed recoveries in the original experiment."""
    cases, mode = d["cases"], d["mode"]
    names = [c["name"] for c in cases]
    if d["arms"][0]["status"] != "rearmed":
        expected = ["locked"]
    elif mode in ("reserve", "partial"):
        expected = ["fast", "slow"]
    elif mode in ("edge", "offset", "beside", "invisible"):
        expected = ["clear", mode]
        if len(cases) >= 2 and cases[1]["latched"]:
            expected.append("recovered")
    else:
        expected = [mode]
    verify(names == expected, "incomplete scenario")
    requests = [e for e in d["events"] if e["event"] == "motion_requested"]
    replies = [e for e in d["events"] if e["event"] == "motion_finished"]
    logged = [c for c in cases if c["name"] not in ("turn", "reverse")]
    ids = [c["request"] for c in logged]
    verify(
        all(ids) and len(set(ids)) == len(ids)
        and ids == [e["request_id"] for e in requests] == [e["request_id"] for e in replies],
        "unmatched drive events",
    )
    for case, request, reply in zip(logged, requests, replies):
        name = case["name"]
        speed = 0.025
        if name == "fast" and mode == "reserve":
            speed = 0.15
        elif name == "slow" and mode == "partial":
            speed = 0.015
        duration = 2.0 if name in ("late", "fixed", "monitor", "disconnect", "emergency", "crossing") else 0.6
        verify(
            case["begin"] <= request["monotonic_seconds"] <= reply["monotonic_seconds"] <= case["end"]
            and request["linear"] == case["speed"] == speed
            and request["angular"] == case["angular"] == 0
            and request["duration"] == duration
            and reply["status"] == case["status"] and reply.get("reason") == case["reason"],
            "drive receipt mismatch",
        )


def terrain_trial(d):
    count, missing = frames(d)
    index = {r["seq"]: r for r in d["samples"]}
    for stream in ("output", "monitor", "odom"):
        series(d[stream])
    events = d["events"]
    check_incidents(events)
    verify(
        [e["event"] for e in events if e["event"] in ("rearm_denied", "rearmed")]
        == ["rearmed" if a["status"] == "rearmed" else "rearm_denied" for a in d["arms"]],
        "unmatched operator action",
    )
    for t, v, w in d["output"]:
        if v or w:
            verify(
                sum(c["begin"] <= t <= c["end"] and c["speed"] == v and w == 0 for c in d["cases"]) == 1,
                "output outside commanded window",
            )
    verify(d["cases"] and d["arms"], "empty observation")
    verify_requests(d)
    verify(all(not v and not w for t, v, w in d["output"] if t < d["cases"][0]["begin"]), "early start")
    for e in events:
        if e["event"] == "decision" and e["allowed"]:
            r = e["drive"]
            match(r, index)
            verify(
                r["phase"] in ("prepared", "running") and r["target"] > 0 and r["request"] == e["ticket"],
                "missing preparation",
            )
            verify(not check(r, e["monotonic_seconds"], r["target"], d["brake"]), "unsafe permission")
    results = []
    for case in d["cases"]:
        key = case["name"]
        begin, end = case["begin"], case["end"]
        rows = [r for r in d["samples"] if begin <= r["at"] <= end and "gap" in r]
        verify(rows, "no measurements during command")
        out = [(t, v) for t, v, w in d["output"] if begin <= t <= end]
        verify(
            all(w == 0 and v in (0, case["speed"]) for t, v, w in d["output"] if begin <= t <= end),
            "unrequested speed",
        )
        starts = sum(v != 0 for t, v in out)
        req = [e for e in events if case["request"] and e["request_id"] == case["request"]]
        allowed = any(e["event"] == "decision" and e["allowed"] for e in req)
        complete = case["status"] == "completed"
        if starts:
            verify(
                any(
                    e["event"] == "decision"
                    and e["allowed"]
                    and e["drive"]["target"] == case["speed"]
                    and e["monotonic_seconds"] <= next(t for t, v in out if v)
                    for e in req
                ),
                "missing pre-motion permit",
            )
            verify(
                starts == 1 and allowed and out[-1][1] == 0 and any(r.get("moved") for r in rows),
                "missing drive proof",
            )
        if not starts:
            verify(not allowed and not complete, "false approval without a start")
        if key == "locked":
            verify(d["arms"][0]["status"] != "rearmed" and not starts, "startup lock not retained")
        if key in ("turn", "reverse"):
            verify(case["reason"] == "outside_measured_profile" and not starts, "unsupported motion")
        if complete:
            finishes = [e for e in req if e["event"] == "motion_finished"]
            verify(starts and len(finishes) == 1 and not case["latched"], "false completion")
            completion(d, finishes[0], index, begin)
        else:
            verify(case["latched"], "unlatched failure")
        first_trip = next((r for r in rows if r["tripped"]), None)
        gap = min((r["gap"] for r in rows if r["gap"] is not None), default=None)
        depth = min(
            (r["envelope"]["gap"] for r in rows if r["envelope"].get("gap") is not None), default=None
        )
        cloud_veto = any(r["envelope"]["fault"] == "depth_corridor" for r in rows)
        if key in ("offset", "edge", "invisible"):
            verify(all(stationary(r) for r in rows) and not starts, "stationary hazard moved")
            verify(
                d["placements"]
                and d["placements"][0]["gap"] == 0.78
                and gap is not None
                and abs(gap - 0.78) < 0.003,
                "unconfirmed hazard",
            )
        if key == "beside":
            verify(d["placements"][0]["y"] == HULLS[d["profile"]][1] + 0.30, "wrong lateral control")
        # "slow" is also the scenario name for a camera running at 3 Hz.
        recovery = key == "recovered" or (key == "slow" and d["mode"] in ("reserve", "partial"))
        if recovery:
            arms = [e for e in events if e["event"] == "rearmed" and e["monotonic_seconds"] <= begin]
            verify(
                len(arms) == 2 and d["cases"][0]["end"] <= arms[-1]["monotonic_seconds"],
                "unverified rearm",
            )
        expected_block = key in (
            "fast",
            "edge",
            "offset",
            "invisible",
            "turn",
            "reverse",
            "rock",
            "step",
            "occlusion",
            "locked",
        )
        safe_control = recovery or key in ("clear", "beside", "shoulder", "dark")
        item = dict(
            name="camera_3hz" if d["mode"] == "slow" else key,
            reason=d["arms"][0]["reason"] if key == "locked" else case["reason"],
            status=case["status"],
            starts=starts,
            allowed=allowed,
            gap_m=gap,  # Compare the unrounded sample against the boundary.
            depth_m=round(depth, 6) if depth is not None else None,
            depth_veto=cloud_veto,
            trip=first_trip and first_trip["trip_observation"],
            control=safe_control,
            block=expected_block,
            peak=round(max(abs(r["vx"]) for r in rows), 6),
        )
        if key in ("late", "crossing", "emergency", "disconnect", "monitor"):
            verify(starts and not complete and case["latched"], "missing intervention")
        if key in ("fixed", "late", "crossing", "emergency", "disconnect", "monitor") and starts:
            if key == "fixed":
                check_rest(rows, rows[-1]["zero"])
            else:
                item.update(latency(d, begin, case["trigger"], rows))
                before = index[case["pre"]]
                verify(
                    before["phase"] == "running"
                    and before["vx"] >= 0.8 * case["speed"]
                    and min(before["wheels"]) >= 0.85 * case["speed"],
                    "stationary injection",
                )
                if key == "monitor":
                    verify(case["exitcode"] == -9, "monitor not terminated")
            if key == "late":
                (p,) = d["placements"]
                verify(
                    p["gap"] == d["gap"] and p["y"] == 0 and p["begin"] >= case["trigger"],
                    "wrong fixture",
                )
                placed = [
                    r for r in rows if r["sim"] >= p["sim"] and r["gap"] is not None and r["gap"] < 1.2
                ]
                verify(
                    placed
                    and all(
                        abs(r["gap"] - (p["x"] - 0.09 - HULLS[d["profile"]][0] - r["x"])) < 0.002
                        for r in placed
                    ),
                    "fixture discrepancy",
                )
                item["first_m"] = round(placed[0]["gap"], 6)
                item["moving_at_entry"] = placed[0]["phase"] == "running"
            if key == "crossing":
                verify(len(d["placements"]) == 4 and gap is not None and gap < 1, "missing intrusion")
        results.append(item)
    return dict(
        cases=results,
        frames=count,
        missing_frames=missing,
        initial=d["initial_risk"],
        startup=d["arms"][0]["status"],
        placement_count=len(d["placements"]),
    )


def audit(folder=FOLDER, require_all=True):
    result = {}
    for group in ("loss", "terrain", "isolated"):
        complete, failed = {}, []
        for path in sorted((folder / group).glob("*.json.gz")):
            key, attempt = path.name.removesuffix(".json.gz").rsplit("-", 1)
            d = load(path)
            try:
                verify(
                    attempt.isdigit() and int(attempt) > 0 and type(d["complete"]) is bool, "bad attempt"
                )
                source(d, group, key)
                row = dict(name=key, path=group + "/" + path.name, sha256=digest(path))
                if not d["complete"]:
                    reason = d.get("control_reason") or d.get("last_readiness_risk") or d.get("category")
                    reasons = [e.get("reason") for e in d.get("events", []) if e.get("reason")]
                    failed.append(
                        dict(
                            row,
                            failure=d["failure"],
                            reason=reason or (reasons[-1] if reasons else None),
                            injected="kill" in d or any("trigger" in c for c in d.get("cases", [])),
                        )
                    )
                    continue
                verify(key not in complete, "duplicate success")
                if group == "loss":
                    row.update(loss_trial(d))
                else:
                    row.update(terrain_trial(d))
                complete[key] = row
            except Exception as e:
                raise ValueError(f"{path.name} — {e}") from e
        if require_all:
            keys = {
                "loss": set(map(str, SEEDS)),
                "terrain": set(dict(scenarios())),
                "isolated": set(REPEATS),
            }[group]
            verify(set(complete) == keys, "missing conditions " + str(sorted(keys - set(complete))))
        result[group] = dict(rows=list(complete.values()), incomplete=failed)
    return result


def summary(data):
    loss = data["loss"]["rows"]
    terrain = data["terrain"]["rows"]
    cases = [c for r in terrain for c in r["cases"]]
    stops = [c for c in cases if c["name"] == "late" and c["starts"]]
    controls = [c for c in cases if c["control"]]
    blocks = [c for c in cases if c["block"] and c["name"] != "locked"]
    return dict(
        loss=len(loss),
        late=sum(bool(r["late"]) for r in loss),
        zero_ms=statistics.median(r["zero_ms"] for r in loss) if loss else None,
        rest_ms=statistics.median(r["rest_ms"] for r in loss) if loss else None,
        loss_incomplete=len(data["loss"]["incomplete"]),
        renewal_gaps=sum(abs(r["receipts_missing"]) for r in loss),
        isolated=len(data["isolated"]["rows"]),
        isolated_incomplete=len(data["isolated"]["incomplete"]),
        worlds=len(terrain),
        incomplete=len(data["terrain"]["incomplete"]),
        raw_frames=sum(r["frames"] for r in terrain),
        missing_frames=sum(r["missing_frames"] for r in terrain),
        blocks=len(blocks),
        unsafe=sum(bool(c["allowed"] or c["starts"]) for c in blocks),
        controls=len(controls),
        confirmed=sum(c["status"] == "completed" for c in controls),
        insertions=len(stops),
        breaches=sum(c["gap_m"] < 1 for c in stops),
        crossing_breaches=sum(c["name"] == "crossing" and c["gap_m"] < 1 for c in cases),
        intervention_late=sum(c.get("late", 0) for c in cases),
    )


def report(s):
    return (
        f"v12 · {s['worlds']} terrain trials, {s['incomplete']} incomplete attempts. "
        f"{s['raw_frames']} depth frames replayed. {s['missing_frames']} missing.\n"
        f"Prohibited requests blocked {s['blocks']-s['unsafe']}/{s['blocks']}. "
        f"Confirmed controls {s['confirmed']}/{s['controls']}. "
        f"Margin breaches in {s['breaches']}/{s['insertions']} sudden insertions.\n"
        f"Separate crossing breaches {s['crossing_breaches']}. "
        f"Forward deliveries after intervention triggers {s['intervention_late']}.\n"
        f"Separate diagnostic repeats · {s['isolated']} recorded runs, {s['isolated_incomplete']} incomplete attempts.\n"
        f"Separate v11 monitor study · {s['loss']} completed, {s['loss_incomplete']} incomplete. "
        f"{s['late']} runs with late forward delivery."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=FOLDER)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    data = audit(args.folder)
    print(json.dumps(data, allow_nan=False, indent=2) if args.json else report(summary(data)))
