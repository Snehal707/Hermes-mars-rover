"""Render a local progress report without including telemetry, credentials or claims."""

import html
import time
from collections import Counter


def page(status):
    rows = []
    counts = Counter()
    total = len(status["cases"])
    for v in range(1, 16):
        cases = [r for r in status["cases"] if r["key"].startswith(f"v{v}/")]
        target = len(cases) * status["target"]
        complete = sum(r["finished"] for r in cases)
        attempted = sum(r["attempts"] for r in cases)
        done = sum(r["finished"] >= status["target"] for r in cases)
        counts.update(dict(complete=complete, attempts=attempted, done=done))
        if cases:
            rows.append(
                f'<tr><th>V{v}</th><td>{done} / {len(cases)}</td><td>{complete} / {target}</td><td>{attempted - complete}</td><td><progress max="{target}" value="{complete}"></progress></td></tr>'
            )
    held = [
        html.escape(r["key"])
        for r in status["cases"]
        if r["attempts"] >= status["limit"] and r["finished"] < status["target"]
    ]
    return f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width, initial-scale=1">
    <title>HERMES | Repeat testing</title><style>body{{font:17px/1.55 system-ui;background:#f6f6f1;color:#162c33;max-width:900px;margin:40px auto;padding:0 5%}}b{{color:#166352}}h1{{line-height:1.1}}div{{overflow:auto}}table{{width:100%;border-collapse:collapse;text-align:left;background:#fff}}td,th{{padding:10px;border-bottom:1px solid #dbdedc;white-space:nowrap}}progress{{accent-color:#0a6654}}small{{color:#4b6064}}</style>
    <b>HERMES / LOCAL VALIDATION</b><h1>{counts["done"]} of {total} conditions repeated</h1>
    <p>{counts["complete"]:,} completed recordings of {total * status["target"]:,} planned · {counts["attempts"] - counts["complete"]:,} attempts without completion credit.</p>
    <small>Last checkpoint {time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(status["updated"]))}. Refresh to load the latest checkpoint.</small>
    <p>A condition needs {status["target"]} separate completed runs. Completion measures data collection. An unsafe outcome still counts as a recording. Results stay unpublished pending verification.</p>
    <div><table><thead><tr><th>Study</th><th>Conditions</th><th>Recordings</th><th>Uncredited</th><th>Coverage</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>
    <p>Conditions at the attempt limit needing review · {len(held)}</p><p>{", ".join(held)}</p></html>"""
