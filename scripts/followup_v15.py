"""Build a private, offline audit sheet. Never alter the website release gate."""

import argparse
from collections import Counter
from html import escape
from pathlib import Path

from repeat_v15 import ROOT, read
from retest_v15 import KEYS, audit
from statistics_v15 import DATA, check

from scripts.score_evidence import verify


def table(caption, headers, rows):
    head = "".join(f'<th scope="col">{escape(s)}</th>' for s in headers)
    cells = []
    for row in rows:
        first, *values = row
        content = "".join(f"<td>{escape(str(x))}</td>" for x in values)
        cells.append(f'<tr><th scope="row">{escape(str(first))}</th>{content}</tr>')
    return f'<div tabindex="0" role="region" aria-label="{escape(caption)}"><table><caption>{escape(caption)}</caption><thead><tr>{head}</tr></thead><tbody>{"".join(cells)}</tbody></table></div>'


def render(summary, repair):
    verify(set(summary["shortfall"]) == set(KEYS), "different follow-up population")
    verify(repair["ready"], "repair audit unfinished")
    v = summary["versions"]
    count = sum(r["conditions"] for r in v.values())
    full = sum(r["full"] for r in v.values())
    overview = table(
        "Historical configurations",
        ("Version", "At target", "Recordings", "No credit", "Attempts"),
        [
            (
                f"V{k}",
                f"{r['full']} / {r['conditions']}",
                r["recordings"],
                r["attempts"] - r["recordings"],
                r["attempts"],
            )
            for k, r in v.items()
        ],
    )
    entries = []
    for key in KEYS:
        rows = [r for r in repair["attempts"] if r["key"] == key]
        complete = repair["credits"][key]
        cases = [
            c
            for r in rows
            if r["complete"]
            for c in r.get("cases", [])
            if c.get("case") == "exposure"
        ]
        starts = (
            f"{sum(c['starts'] > 0 for c in cases)} / {len(cases)}" if cases else "—"
        )
        entries.append(
            (key, 3 - summary["shortfall"][key], complete, len(rows) - complete, starts)
        )
    trials = table(
        "Original and changed setups, by source condition",
        (
            "Source condition",
            "Original / 3",
            "Changed / 3",
            "Changed, no credit",
            "Exposure starts",
        ),
        entries,
    )
    metrics = []
    for key in sorted(summary["monitor"], key=lambda k: int(k[1:])):
        row = summary["monitor"][key]
        metrics.append(
            (
                key,
                f"{row['late_trials']} / {row['recordings']}",
                row["seeds_with_late"],
                row["zero_ms"]["p95"],
                row["rest_ms"]["p95"],
                row["travel_mm"]["p95"],
            )
        )
    watchdog = table(
        "Monitor loss across 100 seeds per version",
        (
            "Version",
            "Late output",
            "Affected seeds",
            "Zero (ms)",
            "Rest (ms)",
            "Travel (mm)",
        ),
        metrics,
    )
    failed = Counter(r["failure"] for r in repair["attempts"] if not r["complete"])
    note = ", ".join(f"{escape(k)} ({n})" for k, n in failed.items()) or "none"
    operator = summary["operator"]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HERMES | Private repeat audit</title><style>
*{{box-sizing:border-box}}body{{margin:0 auto;padding:1.5rem;max-width:63rem;background:#f5f5f1;color:#172e38;font:1rem/1.55 system-ui,sans-serif}}
h1,h2{{line-height:1.18;letter-spacing:-.03em}}h1{{font-size:clamp(2rem,5vw,3.2rem);margin:.5em 0}}h2{{margin-top:2em}}p{{max-width:74ch}}
aside{{border-left:4px solid #994419;padding:.6em 1em;background:#ffedda;color:#722f0c}}
div{{overflow:auto;margin-top:1.5rem}}table{{font-size:.93rem;width:100%;border-spacing:0;background:white;font-variant-numeric:tabular-nums}}
caption{{text-align:left;font-weight:650;padding-bottom:.5rem}}th,td{{text-align:right;padding:.6rem .75rem;border-bottom:1px solid #dae1e0;white-space:nowrap}}th:first-child{{text-align:left}}thead{{color:white;background:#244451}}tbody tr:nth-child(even){{background:#ebf0ed}}header{{color:#315363;font-size:.93rem;font-weight:650;letter-spacing:.06em}}
@media print{{body{{padding:0}}div{{overflow:visible}}table{{font-size:9pt}}tr{{break-inside:avoid}}}}
</style><header>HERMES &nbsp; / &nbsp; PRIVATE AUDIT &nbsp; / &nbsp; GAZEBO</header>
<h1>{full} of {count} original conditions reached three recordings</h1>
<aside>Original coverage remains incomplete. Changes to a test setup can explain an earlier failure, but cannot replace the original observation.</aside>
<p>{summary["recordings"]:,} recordings from {summary["attempts"]:,} attempts. A recording may show an unsafe start. Repeating a seed tests consistency under different scheduling, without adding independent worlds.</p>
<h2>What happened after monitor loss?</h2>
<p>Timing and travel columns show the 95th percentile among completed recordings. A zero command precedes confirmed rest. Observer, speed and braking settings vary across versions.</p>{watchdog}
<p>Separately, {operator["recordings"]} scripted operator trials rejected {operator["blocked"]} locked or unsafe requests and confirmed {operator["recovered"]} authorized recoveries. These scripts provide no human response measurements.</p>
<h2>Which conditions needed a different setup?</h2>
<p>{sum(repair["credits"].values())} verified follow-ups in {len(repair["attempts"])} attempts. Both counts are separate from the original campaign. A dash means the exposure comparison does not apply. Nonzero exposure starts show unsafe motion commands in these static hazard tests.</p>
{trials}<p>Follow-up exclusions by recorded reason — {note}.</p>
<p>The corrections isolate a v2 fault, use later v11 inputs, restore missing simulator geometry or record auxiliary camera startup. The two rover optical repairs converge on the same configuration. No physical braking or independent hardware sensing was tested.</p>
<h2>What was verified?</h2>
<p>The original ledger includes {summary["methods"]["stream replay"]:,} stream replays, {summary["methods"]["sensor replay"]} sensor replays and {summary["methods"]["driver assertions"]} recordings checked by driver assertions. Attempts without credit remain in the ledger.</p>{overview}
</html>"""


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    page = render(check(read(DATA)), audit(ROOT / "reports/v15/retests"))
    with args.output.open("x", encoding="utf-8") as f:
        f.write(page)
