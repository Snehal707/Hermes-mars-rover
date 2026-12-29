"""Render or verify the private comparison briefing using the recorded Bella track."""

import argparse
import json
from pathlib import Path
from film_v14 import render, materials
from replay_crosscheck_v15 import ROOT, audit, verify, load
from replay_v15 import audit as sensors
from verify_film_v14 import verify as verify_movie

HERE = Path(__file__)
FOLDER = ROOT / "reports/v15"
EDIT = json.loads(HERE.with_suffix(".json").read_text())


def scenes():
    series = sensors(FOLDER / "trials")
    study = audit(FOLDER / "comparison")
    verify(
        [r["failure"] for r in study["attempts"] if not r["complete"]]
        == ["TimeoutExpired"],
        "review the negative control caption",
    )
    verify(len(series["attempts"]) == 111, "review the trial denominators")
    for label, ledger in [("audit", series), ("comparison", study)]:
        verify(
            ledger == json.loads((FOLDER / (label + ".json")).read_text()),
            "changed evidence",
        )
    runs = [r for r in series["attempts"] if r["complete"] and r["arm"] == "both"]
    curves = []
    examples = {}
    for vehicle in ("rover", "vacuum"):
        for condition in ("hidden", "low", "silent"):
            cohort = [
                r
                for r in runs
                if r["vehicle"] == vehicle and r["condition"] == condition
            ]
            verify(
                len(cohort) == 3
                and all(r["starts"] == int(condition == "silent") for r in cohort),
                "changed sensor outcomes",
            )
        d = load(FOLDER / "trials" / cohort[0]["file"])
        c = d["cases"][1]
        rows = [r for r in d["samples"] if c["begin"] <= r["at"] <= c["end"]]
        curve = [
            [
                (r["at"] - rows[0]["at"]) / (rows[-1]["at"] - rows[0]["at"]),
                1000 * (r["x"] - rows[0]["x"]),
            ]
            for r in rows
        ]
        verify(abs(max(y for x, y in curve) - cohort[0]["mm"]) < 0.0001, "displacement")
        curves.append(dict(file=cohort[0]["file"], curve=curve))
        for condition in ("displaced", "concealed"):
            group = [
                r
                for r in study["attempts"]
                if r["name"] == vehicle + "_" + condition and r["complete"]
            ]
            verify(
                len(group) == 3
                and all(r["starts"] == int(condition == "concealed") for r in group),
                "changed comparison outcomes",
            )
            if condition == "displaced":
                verify(
                    all(
                        r["recovery"] == "completed" and r["veto"] == "nearer_geometry"
                        for r in group
                    ),
                    "recovery or veto",
                )
            if vehicle == "rover":
                examples[condition] = group[0]
    return dict(
        photos=materials()["photos"],
        curves=curves,
        examples=examples,
        missing=len(study["attempts"]) - 12,
        uncredited=len(series["attempts"]) - 54,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("out", type=Path)
    cli.add_argument("--preview", action="store_true")
    cli.add_argument("--check", action="store_true")
    args = cli.parse_args()
    voice = FOLDER / "narration.mp3"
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
