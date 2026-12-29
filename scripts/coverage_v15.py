"""Bind the three reported cohorts to their frozen ledgers. Coverage is not safety."""

import json
from pathlib import Path
from statistics_v15 import check

ROOT = Path(__file__).resolve().parents[1] / "reports/v15"


def totals(original, changed, studies):
    summary = check(original)
    if set(studies) != {"scatter", "reference", "affinity", "default"}:
        raise ValueError("unexpected point or scheduling study")
    rows = [r for group in studies.values() for r in group["attempts"]]
    unique = set()
    result = []
    for group, credit, expected in (
        (original["rows"], "recorded", (3169, 2812)),
        (changed, "complete", (57, 54)),
        (rows, "complete", (52, 50)),
    ):
        complete = [row for row in group if row[credit] is True]
        if (len(group), len(complete)) != expected:
            raise ValueError("campaign counts differ")
        for row in complete:
            if row["sha256"] in unique:
                raise ValueError("duplicate credited recording")
            unique.add(row["sha256"])
        result.append(dict(attempts=len(group), recorded=len(complete)))
    return dict(
        groups=result,
        recorded=len(unique),
        attempts=sum(g["attempts"] for g in result),
        shortfall=summary["shortfall"],
    )


def snapshot():
    return totals(
        json.loads((ROOT / "repeats.json").read_text()),
        [
            json.loads(line)
            for line in (ROOT / "retests/attempts.jsonl").read_text().splitlines()
        ],
        json.loads((ROOT / "probe.json").read_text()),
    )


if __name__ == "__main__":
    counts = snapshot()
    print(
        f"Three cohorts — {counts['recorded']} credited recordings from "
        f"{counts['attempts']} launches. Includes unsafe starts."
    )
