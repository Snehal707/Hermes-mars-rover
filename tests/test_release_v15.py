"""Release totals cannot substitute repaired inputs for the exhausted runs."""

import json

import pytest

from review15.build import renderer_snapshot
from coverage_v15 import ROOT, totals


def records():
    return (
        json.loads((ROOT / "repeats.json").read_text()),
        [
            json.loads(s)
            for s in (ROOT / "retests/attempts.jsonl").read_text().splitlines()
        ],
        json.loads((ROOT / "probe.json").read_text()),
    )


def test_separate_cohorts_keep_original_gaps():
    summary = totals(*records())
    assert (summary["recorded"], summary["attempts"]) == (2916, 3278)
    assert len(summary["shortfall"]) == 18
    assert sum(summary["shortfall"].values()) == 44


def test_copied_completion_across_studies():
    history, changed, probe = records()
    changed[0]["sha256"] = next(r["sha256"] for r in history["rows"] if r["recorded"])
    with pytest.raises(ValueError, match="duplicate credited"):
        totals(history, changed, probe)


def test_incomplete_renderer_cannot_be_presented_as_ready():
    renderer = json.loads((ROOT / "cell.json").read_text())["renderer"]
    renderer_snapshot(renderer)
    with pytest.raises(ValueError, match="renderer"):
        renderer_snapshot(dict(renderer, ready=True))
    with pytest.raises(ValueError, match="renderer"):
        renderer_snapshot(dict(renderer, attempts=renderer["attempts"][:-1]))


def test_cannot_drop_unsuccessful_launch():
    history, changed, probe = records()
    changed = [r for r in changed if r["complete"]]
    with pytest.raises(ValueError, match="counts"):
        totals(history, changed, probe)
