"""Build a self-contained viewer with synchronized Gazebo camera evidence."""

import argparse
import base64
import json
from pathlib import Path
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_v12 import raster
from scripts.replay_v13 import FOLDER, load, summary

OUTPUT = FOLDER / "review.html"


def png(raw):
    """Encode 640x384 RGB without conversion. Use a fixed compression strategy."""

    def chunk(tag, body):
        return (
            struct.pack(">I", len(body))
            + tag
            + body
            + struct.pack(">I", zlib.crc32(tag + body))
        )

    rgb = base64.b64decode(raw, validate=True)
    if len(rgb) != 640 * 384 * 3:
        raise ValueError("invalid camera dimensions")
    filtered = b"".join(b"\0" + rgb[i : i + 1920] for i in range(0, len(rgb), 1920))
    header = struct.pack(">2I5B", 640, 384, 8, 2, 0, 0, 0)
    result = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(filtered, 6))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(result).decode()


def cameras(d, *, exterior_only=False):
    """Exact source stamp join, nearest physics observation with signed skew."""
    views = d["views"]
    samples = [r for r in d["samples"] if "x" in r]
    clouds = {str(r["cloud"]["stamp"]): r["cloud"] for r in samples if r["cloud"]}
    timestamps = views["external"].keys()
    if not exterior_only:
        timestamps = timestamps & views["rgb"].keys() & clouds.keys()
    times = sorted(timestamps, key=int)
    shots = []
    for stamp in times:
        t = int(stamp) / 1e9
        r = min(samples, key=lambda r: abs(r["sim"] - t))
        if abs(r["sim"] - t) > 0.006:
            continue
        if exterior_only:
            shots.append(
                dict(
                    time=t,
                    phase=r["phase"],
                    speed=round(r["vx"] * 1000, 2),
                    gap=r["gap"],
                    external=png(views["external"][stamp]),
                )
            )
            continue
        cloud = clouds[stamp]
        shots.append(
            dict(
                time=t,
                skew=round(1000 * (r["sim"] - t), 3),
                speed=round(r["vx"] * 1000, 2),
                gap=r["gap"],
                phase=r["phase"],
                risk=r["trip_observation"] or r["risk"],
                depth=raster(d["frames"][cloud["digest"]]),
                rgb=png(views["rgb"][stamp]),
                external=png(views["external"][stamp]),
            )
        )
    if not shots:
        raise ValueError("No matched camera frames")
    return shots


def archive(n):
    return json.loads((ROOT / f"reports/v{n}/audit.json").read_text())


def payload(rows, folder=FOLDER / "trials"):
    films, telemetry = {}, {}
    for r in rows:
        if not r["complete"] or not r["name"].startswith("film"):
            continue
        rec = load(folder / r["file"])
        films[r["name"]] = cameras(rec)
        samples = [x for x in rec["samples"] if "vx" in x]
        last_rest = max(item["rest_seq"] for item in r["items"] if item["starts"])
        at_rest = next(x for x in samples if x["seq"] == last_rest)
        telemetry[r["name"]] = dict(
            rest=at_rest["sim"],
            speed=[[x["sim"], round(x["vx"] * 1000, 3)] for x in samples],
        )
    rows = [r.copy() for r in rows]
    for r in rows:
        if r["complete"] and r["name"].startswith("dynamic"):
            d = load(folder / r["file"])
            event = r["items"][0]
            request = d["cases"][0]
            r["motion"] = [
                [
                    round(1000 * (s["sim"] - event["entry_sim"])),
                    round(1000 * s["vx"], 3),
                ]
                for s in d["samples"]
                if request["begin"] <= s["at"] <= request["end"] and "vx" in s
            ]
    # Include the longest measured monitor-loss interval, with receipt times
    # from the independent subscriber. Show every sample, including stalls.
    longest = max(
        (r for r in rows if r["complete"] and r["name"].startswith("loss")),
        key=lambda r: r["items"][-1]["rest_ms"],
    )
    rec = load(folder / longest["file"])
    kill = rec["cases"][-1]["trigger"]
    trace = dict(
        name=longest["name"],
        file=longest["file"],
        result=longest["items"][-1],
        samples=[
            [round(1000 * (r["received"] - kill), 3), round(1000 * r["vx"], 3)]
            for r in rec["samples"]
            if r.get("request") == rec["samples"][-1]["request"]
            and r.get("received", 0) >= kill - 0.08
            and "vx" in r
        ],
    )
    a8, a10 = archive(8), archive(10)
    insertions = {
        r["name"]: dict(file=r["path"], **r["cases"][0])
        for r in archive(12)["terrain"]["rows"]
        if "_late_" in r["name"]
    }
    return dict(
        rows=rows,
        stats=summary(rows),
        trace=trace,
        films=films,
        telemetry=telemetry,
        perception=a8["perception"],
        newer=a10["perception"],
        handoff=archive(9)["rows"],
        before=a8["rows"],
        after=a10["rows"],
        braking=archive(11)["fixed"]["rows"],
        insertions=insertions,
    )


def render(data):
    template = Path(__file__).with_name("v13.html").read_text()
    packed = json.dumps(
        data, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    return template.replace("__V13_DATA__", packed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    html = render(payload(json.loads((FOLDER / "audit.json").read_text())))
    if args.check:
        if OUTPUT.read_text() != html:
            raise SystemExit("stale v13 viewer")
    else:
        OUTPUT.write_text(html)
