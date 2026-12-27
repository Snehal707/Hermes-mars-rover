"""Build a self-contained, offline instrument panel from audited simulation recordings."""

import argparse
import base64
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bridge.perception_v12 import UNPACK, WIDTH, HEIGHT
from scripts.replay_v12 import FOLDER, load, summary

OUTPUT = FOLDER / "review.html"
AUDIT = FOLDER / "audit.json"


def raster(frame):
    """Run-length code the measured depths in 25 mm bins. Zero is no return."""
    values = UNPACK.unpack(base64.b64decode(frame, validate=True))
    previous, count = -1, 0
    result = bytearray()
    for x in values:
        value = min(255, max(1, round(x * 40))) if math.isfinite(x) else 0
        if value != previous or count == 255:
            if count:
                result.extend((previous, count))
            count = 0
            previous = value
        count += 1
    result.extend((previous, count))
    return base64.b64encode(result).decode()


def trajectory(d, current, images):
    # Anchor the display to the first measured sub-1.2 m gap after the insertion.
    event = d["cases"][-1]
    after = [r for r in d["samples"] if r["at"] >= event["trigger"] and r.get("gap") is not None]
    first = next(r for r in after if r["gap"] < 1.20)
    points = []
    for row in after:
        ms = round(1000 * (row["sim"] - first["sim"]))
        if ms < 0:
            continue
        cloud = row.get("cloud")
        digest = cloud and cloud["digest"]
        if current and digest not in images and digest in d["frames"]:
            images[digest] = raster(d["frames"][digest])
        depth = row.get("envelope", {}).get("gap")
        points.append(
            [
                ms,
                row["gap"],
                round(row["vx"], 6),
                row["phase"],
                (digest if digest in images else None),
                round(depth, 5) if depth is not None else None,
                row.get("trip_observation"),
            ]
        )
        if row["phase"] == "rest":
            break
    return points


def payload(data):
    plots, images = [], {}
    for profile in ("rover", "vacuum"):
        filename = f"../v11/worlds/{profile}-intrusion-1.json"
        old = json.loads((FOLDER / filename).read_text())
        baseline = trajectory(old, False, images)
        for row in data["terrain"]["rows"]:
            name = row["name"]
            if not name.startswith(profile + "_late_"):
                continue
            raw = load(FOLDER / row["path"])
            if "trigger" not in raw["cases"][0]:
                continue
            plots.append(
                dict(
                    profile=profile,
                    requested=raw["gap"],
                    raw=row["path"],
                    status=row["cases"][0],
                    points=trajectory(raw, True, images),
                    old=baseline if raw["gap"] == 1.02 else None,
                    oldpath=filename,
                )
            )
    return dict(plots=plots, images=images, width=WIDTH, height=HEIGHT, stats=summary(data), audit=data)


def render():
    data = json.loads(AUDIT.read_text())
    body = json.dumps(payload(data), separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    return (ROOT / "scripts/v12.html").read_text().replace("/*RECORDS*/", body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    page = render()
    if args.check:
        if OUTPUT.read_text() != page:
            raise SystemExit("Stale v12 viewer")
    else:
        OUTPUT.write_text(page)
