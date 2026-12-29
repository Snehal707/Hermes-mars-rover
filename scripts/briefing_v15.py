"""Build the private 90-second briefing from recorded samples and Bella narration."""

import argparse
import json
from pathlib import Path

from film_v14 import render, materials
from replay_array_v15 import BASE as FOLDER, audit, inspect, load, verify
from replay_crosscheck_v15 import audit as comparison
from verify_film_v14 import verify as verify_movie

HERE = Path(__file__)
EDIT = json.loads(HERE.with_suffix(".json").read_text())


def trace(folder, entry):
    d = load(FOLDER / folder / entry["file"])
    c = d["cases"][1]
    rows = [r for r in d["samples"] if c["begin"] <= r["at"] <= c["end"]]
    duration = rows[-1]["at"] - rows[0]["at"]
    points = [
        [(r["at"] - rows[0]["at"]) / duration, 1000 * (r["x"] - rows[0]["x"])]
        for r in rows
    ]
    verify(abs(max(y for _, y in points) - entry["travel_mm"]) < 0.0001, "travel")
    return dict(file=folder + "/" + entry["file"], curve=points)


def scenes():
    old = comparison(FOLDER / "comparison")["attempts"]
    new = audit(FOLDER / "array")["attempts"]
    verify(
        [r["failure"] for r in old if not r["complete"]] == ["TimeoutExpired"],
        "baseline",
    )
    verify(len(new) == 36, "array attempts")
    curves = []
    for rows, folder, target, starts in [
        (old, "comparison", "concealed", 1),
        (new, "array", "concealed", 0),
        (new, "array", "omitted", 1),
    ]:
        cohort = [r for r in rows if r["complete"] and r["name"].endswith("_" + target)]
        verify(len(cohort) == 6 and all(r["starts"] == starts for r in cohort), target)
        rover = next(r for r in cohort if r["name"].startswith("rover_"))
        if folder == "comparison":
            example = rover
        elif not starts:
            verify(
                all(
                    r["risk"] == "array_range" and r["recovery"] == "completed"
                    for r in cohort
                ),
                "veto",
            )
        else:
            omitted = [r["travel_mm"] for r in cohort]
            continue
        curves.append(trace(folder, rover))
    monitor = [r for r in new if r["name"].startswith("loss_") and r["complete"]]
    verify(len(monitor) == 18 and not any(r["late"] for r in monitor), "monitor")
    loaded = [r for r in monitor if r["name"].endswith("_2")]
    verify(len(loaded) == 9 and max(r["rest_ms"] for r in loaded) == 445.15, "rest")
    contacts = []
    for key, reason, starts in [
        ("rover_normal", "access_open", 0),
        ("vacuum_common", None, 1),
    ]:
        r = inspect(FOLDER / "access" / (key + "-1.json.gz"), key)
        verify(r["complete"] and r["risk"] == reason and r["starts"] == starts, key)
        contacts.append(r)
    return dict(
        photos=materials()["photos"],
        curves=curves,
        example=example,
        contacts=contacts,
        omitted=omitted,
        zero=max(r["zero_ms"] for r in loaded),
        rest=max(r["rest_ms"] for r in loaded),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("out", type=Path)
    cli.add_argument("--preview", action="store_true")
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    voice = FOLDER / "briefing.mp3"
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
            threads=1,
        )
