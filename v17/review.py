"""Create an offline review from selected hash-checked records."""

import argparse
import json
from pathlib import Path

from v16.collect import digest
from v17.verify import read

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "reports"


def series(key):
    baseline = key.startswith("forecast-")
    version = "v16" if baseline else "v17"
    group = (
        "runs"
        if baseline
        else ("matched" if key.startswith(("brake-", "blind-", "sight-")) else "live")
    )
    folder = DATA / version
    path = folder / group / (key + ".json.gz")
    index = json.loads((folder / "trials.json").read_bytes())
    if index[key]["sha256"] != digest(path.read_bytes()):
        raise ValueError(key)
    d = read(path)
    return {
        "key": key,
        "trace": [
            [r[0], round(r[1] * 1000, 3), round(r[3] * 1000, 3), round(r[9] - r[1], 6)]
            for r in d["rows"]
        ],
        "commands": d["decisions"],
        "events": sorted(
            [[n, a["choice"]] for n, _, a in d.get("calls", [])]
            + [
                [n, action + (" accepted" if ok else " denied")]
                for n, action, ok in d["actions"]
            ]
        ),
        "summary": index[key],
    }


def build(output):
    panels = [
        (
            "Shared omission",
            "The point and footprint checks both miss the same stationary box. Only the first run retains a visible surface for the depth camera. The second run demonstrates an unsafe start.",
            "Visible to depth",
            "sight-rover-shared-40040-full",
            "Visual also absent",
            "blind-rover-shared-40040-full",
        ),
        (
            "Braking",
            "The same approaching box and actuator delay with two stopping policies. Watch how far the rover travels after the first stop request.",
            "v16 prediction",
            "forecast-rover-approach-30013-full",
            "v17 earlier veto",
            "brake-rover-approach-30013-full",
        ),
        (
            "Late entry",
            "The box is inserted inside the protected metre. Stopping after that moment cannot undo the breach.",
            "v16 prediction",
            "forecast-rover-late_entry-30070-full",
            "v17 earlier veto",
            "brake-rover-late_entry-30070-full",
        ),
        (
            "AI proposals",
            "The planner sees a clear return in both cases. An optical veto prevents the second request from moving the rover.",
            "Clear path",
            "language-rover-clear-60000-full",
            "Shared omission",
            "language-rover-shared-60060-full",
        ),
        (
            "Recovery",
            "The operator sequence is scripted. Acknowledgement and rearming do not themselves authorize movement. Watch the next proposal.",
            "Rover · approach",
            "mission-rover-handoff-70090-full",
            "Rover · emergency stop",
            "mission-rover-emergency-70120-full",
        ),
    ]
    data = [
        [title, note, [[left, series(a)], [right, series(b)]]]
        for title, note, left, a, right, b in panels
    ]
    source = Path(__file__).with_name("review.html").read_text()
    output.write_text(
        source.replace(
            "/*DATA*/", json.dumps(data, separators=(",", ":")).replace("<", r"\u003c")
        ),
        encoding="utf8",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
