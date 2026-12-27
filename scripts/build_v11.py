"""Build the offline study directly from audited Gazebo command and pose records."""
import argparse
import json
from pathlib import Path

from replay_v11 import FOLDER, BRAKING, pilots, read, results

OUTPUT = FOLDER/"review.html"


def render():
    data = results()
    if data != read(FOLDER/"audit.json"):
        raise ValueError("audit differs from replay")
    data["pilots"] = pilots()
    traces = {}
    for group, source in (("worlds", "campaign"), ("fixed", "fixed")):
        for item in data[source]["rows"]:
            if source == "campaign" and item["mode"] not in BRAKING:
                continue
            d = read(FOLDER/group/item["file"])
            c = d["cases"][-1]
            rows = [r for r in d["samples"] if c.get("trigger", c["begin"]) <= r["at"] <= c["end"]
                    and r.get("gap") is not None and r["gap"] < 1.3]
            traces[item["file"]] = [
                [round((r["sim"]-rows[0]["sim"])*1000), round(r["gap"], 6),
                 round(r["limit"], 6), round(r["vx"], 5), r["phase"]] for r in rows]
    data["traces"] = traces
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return Path(__file__).with_name("v11.html").read_text().replace("@@DATA@@", payload)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    if p.parse_args().check:
        if OUTPUT.read_text() != render():
            raise SystemExit("Rebuild the v11 review")
    else:
        OUTPUT.write_text(render())
