"""Offline v13 validation. No Gazebo bindings, credentials or network required."""

import argparse
import base64
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.adaptive_v12 import check
from bridge.geometry_v11 import HULLS
from bridge.ranging_v13 import forecast, PERIOD
from bridge.supervisor_v13 import fan_fault
from scripts.campaign_v13 import startup_lock, truncated_stop
from scripts.studio_v13 import studio, EXTRA
from scripts.world_v13 import world, config, scenarios, FILES13
from scripts.replay_v12 import (
    FILES,
    load,
    verify,
    digest,
    check_incidents,
    series,
    frames,
    match,
    latency,
    completion,
    check_rest,
    stationary,
)

FOLDER = ROOT / "reports/v13"
ACTIVE = ("monitor", "late", "crossing", "disconnect", "emergency")
HAZARDS = ("invisible", "offset", "edge", "fast", "reverse", "turn")
CONTROLS = ("nominal", "recovered", "clear", "slow", "shoulder", "beside")


def source(d, name):
    expected = config(name)
    studio_take = d.get("studio") is True
    if studio_take:
        verify(expected.get("film"), "graphics changes outside film")
        expected.update(studio=True)
    verify(
        isinstance(d["complete"], bool)
        and d.get("film", False) == expected.get("film", False),
        "wrong recording type",
    )
    verify(
        d["environment"] == "Gazebo" and all(d[k] == v for k, v in expected.items()),
        "wrong scenario",
    )
    verify(
        {
            k: digest(ROOT / k)
            for k in FILES + FILES13 + ([EXTRA] if studio_take else [])
        }
        == d["sha256"],
        "changed source",
    )
    with TemporaryDirectory() as tmp:
        path = (studio if studio_take else world)(Path(tmp), expected)
        verify(
            digest(path) == d["world_sha256"]
            and digest(Path(tmp) / "perseverance/model.sdf") == d["model_sha256"],
            "world mismatch",
        )


def validate_fan(d):
    current = previous = None
    slope = max(0.0, -3.721 * math.sin(math.radians(d.get("grade", 0))))
    for r in d["samples"]:
        if "failure" in r:
            verify(r["phase"] != "running" or r["tripped"], "missing physics trip")
            continue
        frame = r["fan"]
        if not current or frame["sim"] != current["sim"]:
            verify(
                not current or PERIOD - 1e-8 <= frame["sim"] - current["sim"] <= 0.05,
                "fan interval",
            )
            previous, current = current, frame
            verify(frame["sim"] == r["sim"] or previous is None, "scan clock")
        verify(
            frame == current and 0 <= r["sim"] - frame["sim"] <= PERIOD + 0.001,
            "stale scan",
        )
        verify(math.isclose(slope, r["downhill"], abs_tol=1e-8), "wrong grade")
        speed = max(r["target"], abs(r["vx"]), *map(abs, r["wheels"]))
        prediction = forecast(d["profile"], frame, previous, speed, r["downhill"])
        verify(prediction == r["forecast"], "prediction changed")
        if prediction["fault"]:
            verify(
                r["risk"] and (r["phase"] != "running" or r["tripped"]),
                "unprotected forecast",
            )


def expected_cases(d):
    mode = d["mode"]
    if startup_lock(d):
        return ["locked"]
    if mode == "monitor":
        return ["clear", "monitor"]
    if mode == "reserve":
        return ["fast", "slow"]
    if mode in ("edge", "offset", "beside", "invisible"):
        return ["clear", mode] + (["recovered"] if d["cases"][1]["latched"] else [])
    return [mode]


def verify_case(d, c, index):
    key, begin, end, speed = c["name"], c["begin"], c["end"], c["speed"]
    rows = [r for r in index.values() if begin <= r["at"] <= end and "x" in r]
    out = [(t, v) for t, v, w in d["output"] if begin <= t <= end]
    starts = [t for t, v in out if v]
    verify(
        rows
        and speed
        == {"fast": 0.15, "reverse": -0.025, "turn": 0.025}.get(key, d["speed"]),
        "speed mismatch",
    )
    events = [
        e for e in d["events"] if c["request"] and e["request_id"] == c["request"]
    ]
    approvals = [e for e in events if e["event"] == "decision" and e["allowed"]]
    if key not in ("turn", "reverse"):
        (req,) = [e for e in events if e["event"] == "motion_requested"]
        (finish,) = [e for e in events if e["event"] == "motion_finished"]
        verify(
            begin <= req["monotonic_seconds"] <= finish["monotonic_seconds"] <= end
            and req["linear"] == speed
            and req["angular"] == c["angular"] == 0
            and req["duration"] == (2.0 if key in ACTIVE else 0.6)
            and finish["status"] == c["status"]
            and finish.get("reason") == c["reason"],
            "request mismatch",
        )
    else:
        verify(
            c["reason"] == "outside_measured_profile"
            and c["angular"] == (0.1 if key == "turn" else 0.0),
            "unsupported motion",
        )
    complete = c["status"] == "completed"
    verify(c["latched"] is not complete, "unexpected latch")
    if starts:
        verify(
            len(starts) == 1
            and approvals
            and approvals[0]["monotonic_seconds"] <= starts[0]
            and out[-1][1] == 0
            and any(r["moved"] for r in rows),
            "invalid start",
        )
        ticket = approvals[0]["ticket"]
        driven = [r for r in rows if r["request"] == ticket]
        verify(
            driven
            and driven[-1]["zero"]
            and any(r["phase"] == "running" and r["target"] == speed for r in driven),
            "missing drive ticket",
        )
        rest = check_rest(driven, driven[-1]["zero"])
        verify(
            all(stationary(r) for r in driven if r["seq"] >= rest["seq"]),
            "restart after rest",
        )
    else:
        verify(not complete and not approvals, "unsupported approval")
    if complete:
        completion(d, finish, index, begin)
    if key == "locked":
        verify(
            d["arms"][0]["status"] != "rearmed" and not starts and not approvals,
            "unsafe startup",
        )
    if key in HAZARDS:
        verify(
            not starts and not approvals and all(map(stationary, rows)), "unsafe start"
        )
    if key in ("slow", "recovered"):
        verify(
            len(
                [
                    e
                    for e in d["events"]
                    if e["event"] == "rearmed" and e["monotonic_seconds"] < begin
                ]
            )
            == 2,
            "unconfirmed rearm",
        )
    gap = min((r["gap"] for r in rows if r["gap"] is not None), default=None)
    if key in ("invisible", "offset", "edge"):
        verify(
            abs(gap - 0.78) < 0.003 and d["placements"][0]["gap"] == 0.78,
            "missing hazard",
        )
    item = dict(
        case=key,
        status=c["status"],
        reason=c["reason"],
        starts=len(starts),
        gap_m=gap,
        fan=next(
            (r["forecast"]["fault"] for r in rows if r["forecast"]["fault"]), None
        ),
        depth=any(r["envelope"].get("fault") == "depth_corridor" for r in rows),
        trip=next(
            (
                r["trip_observation"]
                for r in rows
                if r["tripped"] and r["trip_observation"]
            ),
            None,
        ),
    )
    if starts:
        item.update(
            rest_seq=rest["seq"],
            start_seq=next(r["seq"] for r in driven if r["phase"] == "running"),
            wheel_delta_mm_s=round(
                1000 * max(abs(v - r["vx"]) for r in driven for v in r["wheels"]), 4
            ),
            max_feedback_ms=round(
                1000 * max(r["received"] - r["at"] for r in driven), 4
            ),
        )
    if key == "invisible":
        denial = next(
            e for e in events if e["event"] == "decision" and not e["allowed"]
        )
        r = denial["drive"]
        match(r, index)
        returns = r["fan"]["returns"]
        estimate = returns.get(r["forecast"]["track"])
        item["at_denial"] = dict(
            lidar=denial["lidar_min_m"],
            lower=denial["lower_min_m"],
            depth=denial["depth_min_m"],
            wide=r["envelope"].get("gap"),
            occupied=denial["occupancy"]["occupied"],
            fan_m=estimate and estimate[0],
            actual=r["gap"],
            reason=denial["reason"],
        )
    if key == "dropout":
        verify(
            starts and not complete and item["fan"] == "fan_missing",
            "no lost sensor trip",
        )
    if key in ACTIVE:
        trigger = c["trigger"]
        pre = index[c["pre"]]
        verify(
            starts
            and pre["phase"] == "running"
            and pre["vx"] >= 0.8 * speed
            and min(pre["wheels"]) >= 0.85 * speed
            and pre["request"] == ticket
            and begin <= trigger <= c["reply"] <= end,
            "stationary trigger",
        )
        if key in ("monitor", "emergency", "disconnect"):
            verify(not complete, "missing intervention")
        if key == "monitor":
            verify(
                c["exitcode"] == -9
                and rows[-1]["tripped"]
                and any(
                    r["received"] + d["delay_ms"] / 1000 <= trigger
                    and r["vx"] >= 0.8 * speed
                    and min(r["wheels"]) >= 0.85 * speed
                    for r in driven
                ),
                "monitor not lost during motion",
            )
        item.update(latency(d, begin, trigger, rows))
        if key in ("crossing", "late"):
            poses = d["placements"]
            front, width, _ = HULLS[d["profile"]]
            ys = (
                [width + v for v in (0.68, 0.56, 0.44, 0.32, 0.20, 0.08, -0.04)]
                if key == "crossing"
                else [0.0]
            )
            verify(
                [p["y"] for p in poses] == ys
                and all(
                    p["gap"] == d["gap"]
                    and trigger <= p["begin"] <= p["end"] <= c["reply"]
                    for p in poses
                ),
                "wrong injection",
            )
            observed = [
                r
                for r in rows
                if r["sim"] >= poses[0]["sim"]
                and r["gap"] is not None
                and r["gap"] < 1.2
            ]
            verify(
                observed
                and all(
                    any(
                        abs(r["gap"] - (p["x"] - 0.09 - front - r["x"])) < 0.002
                        for p in poses
                    )
                    for r in observed
                ),
                "no intrusion",
            )
            first = observed[0]
            # Geometry is in simulation time. Do not mix that timebase with the host kill timer.
            first_trip = next((r for r in rows if r["tripped"]), None)
            item.update(
                prediction_trip=bool(
                    first_trip
                    and first_trip["risk"] == "predicted_entry"
                    and first_trip["phase"] == "running"
                    and first_trip["forecast"]["fault"] == "predicted_entry"
                ),
                rest_sim=rest["sim"],
                confirmed_rest_at_entry=rest["seq"] <= first["seq"],
                before_entry_ms=round(1000 * (first["sim"] - rest["sim"]), 3),
                samples_after_entry=sum(r["seq"] >= first["seq"] for r in rows),
            )
            item.update(
                first_m=first["gap"],
                held=gap >= 1.0,
                zero_before_entry=rows[-1]["zero"] < first["at"],
                rest_at_entry=stationary(first),
                entry_sim=first["sim"],
                closure_mm=round((first["gap"] - gap) * 1000, 3),
            )
    return item


def validate_streams(d):
    count, _ = frames(d)
    validate_fan(d)
    index = {r["seq"]: r for r in d["samples"]}
    verify(len(index) == max(index) - min(index) + 1, "physics sequence gap")
    for stream in ("output", "monitor", "odom"):
        series(d[stream])
    events = d["events"]
    check_incidents(events)
    verify(
        [e["event"] for e in events if e["event"] in ("rearm_denied", "rearmed")]
        == [
            "rearmed" if a["status"] == "rearmed" else "rearm_denied" for a in d["arms"]
        ],
        "operator mismatch",
    )
    verify([c["name"] for c in d["cases"]] == expected_cases(d), "wrong requests")
    verify(
        [c["request"] for c in d["cases"] if c["request"]]
        == [e["request_id"] for e in events if e["event"] == "motion_requested"],
        "unmatched request",
    )
    for t, v, w in d["output"]:
        verify(
            not w
            and (
                not v
                or sum(
                    c["begin"] <= t <= c["end"] and c["speed"] == v for c in d["cases"]
                )
                == 1
            ),
            "unexpected drive",
        )
    for e in events:
        if e["event"] == "decision" and e["allowed"]:
            r = e["drive"]
            match(r, index)
            verify(
                r["phase"] in ("prepared", "running")
                and r["target"] > 0
                and r["request"] == e["ticket"]
                and not r["risk"]
                and not r["tripped"]
                and not fan_fault(r)
                and not check(r, e["monotonic_seconds"], r["target"], d["brake"]),
                "unsafe permit",
            )
    return index, count


def trial(d):
    index, count = validate_streams(d)
    items = [verify_case(d, c, index) for c in d["cases"]]
    cameras = 0
    if d.get("film"):
        stamps = {str(r["cloud"]["stamp"]) for r in index.values() if r.get("cloud")}
        for k in ("rgb", "external"):
            stream = d["views"][k]
            verify(
                all(
                    len(base64.b64decode(v, validate=True)) == 640 * 384 * 3
                    for v in stream.values()
                ),
                "bad RGB",
            )
            stamps.intersection_update(stream)
        cameras = len(stamps)
        verify(cameras > 0, "no matched cameras")
    return dict(items=items, samples=len(index), frames=count, cameras=cameras)


def audit(folder=FOLDER / "trials", partial=False):
    rows = []
    complete = set()
    paths = sorted(folder.glob("*.json.gz"))
    for marker in sorted(folder.glob("*.interrupted")):
        name, attempt = marker.stem.split("-")
        spec = config(name)
        verify(marker.stat().st_size == 0, "expected empty launch marker")
        rows.append(
            dict(
                name=name,
                file=marker.name,
                sha256=digest(marker),
                attempt=int(attempt),
                profile=spec["profile"],
                speed=spec["speed"],
                grade=spec.get("grade", 0),
                mode=spec["mode"],
                gap=spec.get("gap"),
                complete=False,
                failure="interrupted",
                category="No recording",
                triggered=False,
                outcomes=[],
            )
        )
    for path in paths:
        if partial and not path.stat().st_size:
            continue
        name, attempt = path.name.removesuffix(".json.gz").split("-")
        try:
            d = load(path)
            source(d, name)
            result = dict(
                name=name,
                file=path.name,
                sha256=digest(path),
                attempt=int(attempt),
                profile=d["profile"],
                speed=d["speed"],
                grade=d.get("grade", 0),
                mode=d["mode"],
                gap=d.get("gap"),
                complete=d["complete"],
            )
            if truncated_stop(d):
                verify(
                    d["cases"][-1]["latched"] and d["output"][-1][1:] == [0, 0],
                    "missing film refusal",
                )
                result.update(
                    complete=False,
                    failure="rest unobserved",
                    category="Recording ended during braking",
                    outcomes=[c.get("status") for c in d["cases"]],
                    triggered=False,
                )
            elif startup_lock(d):
                trial(d)
                result.update(
                    complete=False,
                    failure="startup lock",
                    category=d["arms"][0]["reason"],
                    triggered=False,
                    outcomes=["locked"],
                )
            elif d["complete"]:
                verify(name not in complete, "duplicate success")
                result.update(trial(d))
                complete.add(name)
            else:
                requests = d.get("cases", [])
                result.update(
                    starts=sum(bool(v or w) for _, v, w in d.get("output", [])),
                    causes=[c.get("reason") for c in requests],
                    failure=d["failure"],
                    category=d.get("category"),
                    triggered=any("trigger" in c for c in d.get("cases", [])),
                    outcomes=[c.get("status") for c in d.get("cases", [])],
                )
                # Shutdown can fail after the trial function has finished. Verify
                # the captured physics, but never score this as a clean run.
                if (
                    d["failure"] == "TimeoutExpired"
                    and requests
                    and all("end" in c for c in requests)
                    and not startup_lock(d)
                ):
                    result["diagnostic"] = trial(d)
            rows.append(result)
        except Exception as exc:
            if not partial:
                raise ValueError(path.name) from exc
            print(path.name, type(exc).__name__, exc)
    if not partial:
        verify(complete == set(dict(scenarios())), "unrecorded trials")
        for name in complete:
            ids = [r["attempt"] for r in rows if r["name"] == name]
            verify(sorted(ids) == list(range(1, len(ids) + 1)), "attempt gap")
    return rows


def summary(rows):
    result = {}
    for group in ("loss", "dynamic", "control", "vacuum", "fault", "film"):
        selected = [r for r in rows if r["name"].startswith(group)]
        cases = [c for r in selected for c in r.get("items", [])]
        active = [c for c in cases if c["case"] == "monitor"]
        controls = [c for c in cases if c["case"] in CONTROLS]
        first = [r for r in selected if r["attempt"] == 1]
        result[group] = dict(
            first_completions=sum(r["complete"] for r in first),
            first_attempts=len(first),
            completed=sum(r["complete"] for r in selected),
            incomplete=sum(not r["complete"] for r in selected),
            controls=len(controls),
            confirmed=sum(c["status"] == "completed" for c in controls),
            blocked=sum(c["case"] in HAZARDS and not c["starts"] for c in cases),
            monitor=len(active),
            late=sum(c["late"] for c in active),
            max_zero_ms=max((c["zero_ms"] for c in active), default=None),
            max_rest_ms=max((c["rest_ms"] for c in active), default=None),
            max_mm=max((c["travel_mm"] for c in active), default=None),
        )
        for k in ("late", "crossing"):
            a = [c for c in cases if c["case"] == k]
            result[group][k + "_trials"] = dict(
                total=len(a),
                held=sum(c["held"] for c in a),
                early=sum(c["zero_before_entry"] for c in a),
                rest=sum(c["rest_at_entry"] for c in a),
                confirmed_rest=sum(c["confirmed_rest_at_entry"] for c in a),
                predictive=sum(c["prediction_trip"] for c in a),
            )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--partial", action="store_true")
    parser.add_argument("--write", action="store_true")
    opts = parser.parse_args()
    data = audit(partial=opts.partial)
    output = FOLDER / "audit.json"
    if opts.write and not opts.partial:
        output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    if not opts.partial:
        verify(data == json.loads(output.read_text()), "v13 audit mismatch")
    for name, totals in summary(data).items():
        if totals["completed"] or totals["incomplete"]:
            print(name, totals)
