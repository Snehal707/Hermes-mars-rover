"""Build a portable, read-only page from reviewed Gazebo recordings."""
import argparse
from base64 import b64encode
import json
from pathlib import Path
from replay_v8 import FOLDER, ROOT, audit

OUTPUT = ROOT / "dashboard/public/v8.html"


def signals(profile, delay):
    path = ROOT / f"reports/v7/loss/{profile}-{delay}.json"
    row = json.loads(path.read_bytes())
    def samples(key, column):
        return [[round((at-row["kill"])*1000, 3), round(values[column], 4)]
                for at, *values in row[key] if at > row["start"]-.2]
    return dict(speed=samples("odom", 1), commands=samples("output", 0))


def render():
    data = audit()
    data["pairs"] = {str(delay): [signals(mode, delay) for mode in ("stock", "leased")]
                     for delay in (0, 30, 65)}
    data["frames"] = [b64encode((FOLDER/f"{name}.png").read_bytes()).decode("ascii")
                      for name in ("operator", "acknowledged", "rearmed", "stopped")]
    return Path(__file__).with_name("v8.html").read_text().replace(
        "/*RECORDS*/", json.dumps(data, separators=(",", ":")).replace("<", r"\u003c"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    text = render()
    if parser.parse_args().check:
        if OUTPUT.read_text() != text:
            raise SystemExit("Rebuild the v8 review")
    else:
        OUTPUT.write_text(text)
