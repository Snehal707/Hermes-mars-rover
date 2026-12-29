"""Render the V15 submission film offline from measured data and Bella narration."""

import argparse
import json
from pathlib import Path

from briefing_v15 import trace
from build_v13 import cameras
from coverage_v15 import snapshot
from film_v14 import render
from replay_array_v15 import BASE as ROOT, audit, load, verify
from replay_probe_v15 import report
from replay_v14 import digest
from verify_film_v14 import verify as verify_movie

HERE = Path(__file__)
EDIT = json.loads(HERE.with_suffix(".json").read_text())


def scenes():
    archive = ROOT.parent / "v13"
    shot = next(
        r
        for r in json.loads((archive / "audit.json").read_text())
        if r["complete"] and r["name"] == "film0"
    )
    path = archive / "trials" / shot["file"]
    verify(digest(path) == shot["sha256"], "camera mismatch")
    frames = [f for f in cameras(load(path)) if f["time"] >= 1.1]
    verify(
        frames[-1]["speed"] == 0 and max(r["speed"] for r in frames) == 25, "archive"
    )
    study = report()
    verify(study == json.loads((ROOT / "probe.json").read_text()), "probe mismatch")
    groups = {}
    for group, settings in [
        ("scatter", [("point", 8, 0), ("drop", 8, 1)]),
        ("reference", [("receiver", 6, 0), ("intact", 6, 0), ("upstream", 6, 1)]),
    ]:
        for suffix, count, starts in settings:
            rows = [
                r for r in study[group]["attempts"] if r["name"].endswith("_" + suffix)
            ]
            verify(
                len(rows) == count
                and all(
                    r["complete"]
                    and r["starts"] == starts
                    and (starts or r["recovery"] == "completed")
                    for r in rows
                ),
                suffix,
            )
            groups[suffix] = rows

    def rover(name):
        return next(
            r for r in groups[name] if r["file"] == "rover_" + name + "-1.json.gz"
        )

    curves = [trace("scatter", rover("drop")), trace("reference", rover("receiver"))]
    new = audit(ROOT / "array")["attempts"]
    monitor = [r for r in new if r["name"].startswith("loss_") and r["complete"]]
    verify(len(monitor) == 18 and not any(r["late"] for r in monitor), "monitor")
    loaded = [r for r in monitor if r["name"].endswith("_2")]
    verify(len(loaded) == 9 and max(r["rest_ms"] for r in monitor) == 445.15, "rest")
    profiles = []
    for profile in ("rover", "vacuum"):
        rows = [
            r
            for cohort in groups.values()
            for r in cohort
            if r["name"].startswith(profile + "_")
        ]
        # report() checks each initial drive, incident order and renewed motion.
        recoveries = sum(r["recovery"] == "completed" for r in rows)
        verify(len(rows) == 17 and recoveries == 10, "unexpected control counts")
        profiles.append(dict(clear=len(rows), recovery=recoveries))
    timings = [r["decision_ms"] for r in groups["receiver"]]
    return dict(
        photos=[f["external"] for f in frames],
        telemetry=[[f["time"], abs(f["speed"])] for f in frames],
        curves=curves,
        profiles=profiles,
        travel=[r["travel_mm"] for r in groups["upstream"]],
        minimum=min(timings),
        maximum=max(timings),
        counts=snapshot(),
        zero=max(r["zero_ms"] for r in loaded),
        rest=max(r["rest_ms"] for r in loaded),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("out", type=Path)
    cli.add_argument("--preview", action="store_true")
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    voice = ROOT / "final.mp3"
    if args.check:
        verify_movie(args.out, voice, EDIT)
    else:
        render(
            args.out,
            voice,
            EDIT,
            args.preview,
            scenes=scenes,
            canvas=HERE.with_suffix(".js"),
            threads=3,
        )
