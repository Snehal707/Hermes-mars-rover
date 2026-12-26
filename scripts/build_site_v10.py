"""Generate the read-only Pages entry point from the checked records."""
import argparse
from base64 import b64encode
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.replay import read
from scripts.replay_v8 import audit as baseline
from scripts.replay_v10 import audit

OUTPUT = ROOT/"dashboard/public/v10.html"


def trace(version, row):
    record = read(ROOT/f"reports/{version}/worlds"/row["file"])
    at = record["kill"]
    samples = [[round((t-at)*1000, 3), round(v, 6)] for t, _, v in record["odom"]
               if 0 <= t-at <= 1.2]
    forwards = [round((t-at)*1000, 3) for t, v, _ in record["output"] if t > at and v > 0]
    if not samples or max(v for _, v in samples) > .16 or row["rest_ms"] > 1200:
        raise ValueError("Trace outside display range")
    return dict(**row, samples=samples, forwards=forwards)


def render():
    before, after = baseline(), audit()
    for version, data in (("v8", before), ("v10", after)):
        if read(ROOT/f"reports/{version}/audit.json") != data:
            raise ValueError(f"Review {version} evidence before building")
    pairs = {new["seed"]: [trace("v8", old), trace("v10", new)]
             for old, new in zip(before["rows"], after["rows"], strict=True)}
    scenes = {}
    for mode in ("hidden", "offset"):
        d = read(ROOT/f"reports/v10/perception/{mode}-852-1.json")
        for c in d["cases"]:
            if c["name"] == mode or (mode == "hidden" and c["name"] == "clear"):
                s = c["sample"]
                decision, = [e for e in d["events"] if e["request_id"] == c["request"]
                             and e["event"] == "decision"]
                scenes[c["name"]] = dict(mast=s["lidar_min_m"], depth=s["depth_min_m"],
                    occupied=decision["occupancy"]["occupied"], allowed=decision["allowed"],
                    starts=sum(v > 0 for _, v, _ in d["output"][c["begin"]:c["end"]]),
                    surface=3.5 if c["name"] == "clear" else d["x"],
                    origin=3.5 if c["name"] == "clear" else d["model_x"], file=f"{mode}-852-1.json")
    if [(scenes[k]["allowed"], scenes[k]["starts"]) for k in ("hidden", "clear", "offset")] != [
            (False, 0), (True, 1), (True, 1)]:
        raise ValueError("Scene outcomes changed")
    payload = json.dumps(dict(pairs=pairs, scenes=scenes), separators=(",", ":"),
                         allow_nan=False).replace("<", r"\u003c")
    photo = b64encode((ROOT/"reports/v5/exterior.png").read_bytes()).decode("ascii")
    template = Path(__file__).with_name("site_v10.html").read_text()
    return template.replace("@@PHOTO@@", photo).replace("@@DATA@@", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    result = render()
    if parser.parse_args().check:
        if OUTPUT.read_text() != result:
            raise SystemExit("Rebuild v10 site")
    else:
        OUTPUT.write_text(result)
