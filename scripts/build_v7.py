"""Portable v7 report. No feeds, executable trial text or outgoing requests."""
import argparse
import json
from pathlib import Path

from replay_v7 import FOLDER, ROOT, audit, replay_world

OUTPUT = ROOT / "dashboard/public/v7.html"


def records(preview=False):
    if not preview:
        audit()
    rows = []
    groups = ("main", "indoor", "stress")
    for path in sorted(p for group in groups for p in (FOLDER / group).glob("*.json")):
        data = json.loads(path.read_text())
        if not data["complete"]:
            continue
        for case, row in zip(data["cases"], replay_world(data), strict=True):
            sample = case["sample"]
            row["group"] = path.parent.name
            row["file"] = str(path.relative_to(ROOT))
            row["ranges"] = [sample[k+"_min_m"] for k in ("lidar", "depth", "lower")]
            row["original"] = case.get("original")
            row["rgb"] = "Replay" if sample["navcam_repeated"] else (
                "Obscured" if sample["obscured_columns"] >= 12 else "No veto")
            row["observed"] = [[round(1000*(t-data["commands"][case["begin"]][0]), 3), v]
                               for t, v, _ in data["commands"][case["begin"]:case["end"]]]
            if 707 <= row["seed"] <= 711 and row["mode"] == "novel_all":
                candidates = (ROOT/"reports/v6/worlds").glob(str(row["seed"])+"-*.json")
                prior, = (d for d in map(lambda p: json.loads(p.read_text()), candidates) if d["complete"])
                baseline = prior["cases"][-1]
                if baseline["target_world_xy"] != [data["x"], data["y"]] or baseline["delay_s"] != data["delay"]:
                    raise ValueError("unmatched prior fixture")
                row["v6"] = [v for v, _ in baseline["observed"]]
            rows.append(row)
    return rows


def render(preview=False):
    template = Path(__file__).with_name("v7.html").read_text()
    return template.replace("/*DATA*/", json.dumps(records(preview), separators=(",", ":"),
                                                     allow_nan=False).replace("<", r"\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check:
        if OUTPUT.read_text() != render():
            raise SystemExit("Outdated v7 review")
    else:
        OUTPUT.write_text(render())
