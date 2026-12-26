"""Build the read-only review from the checked Gazebo evidence."""
import argparse
from base64 import b64encode
import json
from pathlib import Path

from build_v8 import signals
from replay_delay import FOLDER, ROOT, audit, check_browser, timestamp
from replay_v8 import audit as watchdog_audit

OUTPUT = ROOT / "dashboard/public/v9.html"


def timeline(row):
    """Select measured events, using the locked checkpoint as the clock origin."""
    record = json.loads((FOLDER / "worlds" / row["file"]).read_bytes())
    stages = []
    origin = record["start"]

    def add(key, at, distance=None):
        stages.append(dict(key=key, t=round(at-origin, 3),
                           mast=None if distance is None else round(distance, 3)))

    requests = {identifier: label for label, identifier in record["requests"]}
    for event in record["events"]:
        kind = event["event"]
        at = timestamp(event)
        if kind == "decision" and event["request_id"] in requests:
            label = requests.pop(event["request_id"])
            add(label, at, event["lidar_min_m"])
        elif stages and kind in ("rearmed", "rearm_denied", "acknowledged"):
            add("initial_ack" if at <= origin and kind == "acknowledged" else kind,
                at, event.get("lidar_min_m"))
    add("wait", origin, record["samples"][1]["lidar_min_m"])
    if row["recovered"]:
        forward = next(t for t, v, _ in record["output"] if v > 0)
        zero = next(t for t, v, _ in record["output"] if t > forward and v == 0)
        add("forward", forward)
        add("zero", zero)
        add("rest", record["odom"][-1][0])
    stages.sort(key=lambda step: step["t"])
    return dict(**row, stages=stages)


def encode(path):
    return b64encode(path.read_bytes()).decode("ascii")


def render():
    data = watchdog_audit()
    check_browser()
    delays = audit()
    data["runs"] = [timeline(row) for row in delays["rows"]]
    data["pairs"] = {str(delay): [signals(mode, delay) for mode in ("stock", "leased")]
                     for delay in (0, 30, 65)}
    data["frames"] = [encode(FOLDER / "browser" / f"{name}.png")
                      for name in ("operator", "acknowledged", "rearmed", "stopped")]
    template = Path(__file__).with_name("v9.html").read_text()
    records = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return template.replace("/*PHOTO*/", encode(ROOT/"reports/v5/exterior.png")).replace(
        "/*RECORDS*/", records)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    text = render()
    if parser.parse_args().check:
        if OUTPUT.read_text() != text:
            raise SystemExit("Rebuild the v9 review")
    else:
        OUTPUT.write_text(text)
