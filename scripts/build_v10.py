"""Build the offline matched-seed comparison. No external JavaScript or fonts."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.replay_v8 import audit as baseline
from scripts.replay_v10 import audit, FOLDER

OUTPUT = FOLDER/"review.html"


def render(old, new):
    pairs = {r["seed"]: {"v10": r} for r in new["rows"]}
    for row in old["rows"]:
        if row["seed"] in pairs:
            pairs[row["seed"]]["v8"] = row
    results = []
    for version, data in (("v8", old), ("v10", new)):
        metrics = data["summary"]["all"]
        late = sum(r["late"] > 0 for r in data["rows"])
        results.append(f'<tr><th scope="row">{version}</th><td>{late}/{metrics["n"]}</td>'
                       f'<td>{metrics["zero_ms"][1]:.1f}</td><td>{metrics["rest_ms"][1]:.1f}</td></tr>')
    # Escape HTML delimiters even though values originate from validated numeric rows.
    payload = json.dumps(pairs, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    failures = ""
    for r in new["incomplete"]:
        label = {0: "No start", 1: "One start", 2: "Two starts"}[r["forward"]]
        stage = {"timeout: <lambda>": "Timed out waiting for movement",
                 "not moving at injection": "Movement ended before injection",
                 "input acquisition slow": "Sensor acquisition exceeded 700 ms"}.get(r["stage"], "Stopped early")
        failures += f'<li><a href="worlds/{r["file"]}">{r["file"]}</a> · {label} · {stage}</li>'
    optics = []
    labels = {"disconnected": "No signal", "hidden": "Hidden surface",
              "intrusion": "During motion", "offset": "Shifted origin"}
    for row in new["perception"]:
        case, = [c for c in row["cases"] if c["name"] == row["mode"]]
        outcome = "Blocked"
        if "rest_ms" in case:
            outcome = f'Zero in {case["zero_ms"]:.1f} ms · Rest in {case["rest_ms"]:.1f} ms'
        elif case["approved"]:
            delivery = "forward observed" if case["delivered"] else "only zeros observed"
            outcome = f'<strong>Unsafe approval</strong> · {delivery}'
        optics.append(f'<tr><th scope="row">{labels[row["mode"]]}</th>'
                      f'<td><a href="perception/{row["file"]}">{row["seed"]}</a></td><td>{outcome}</td></tr>')
    return ((ROOT/"scripts/review_v10.html").read_text()
            .replace("@@PAIRS@@", payload).replace("@@SUMMARY@@", "".join(results))
            .replace("@@COUNT@@", str(len(new["incomplete"]))).replace("@@LIST@@", failures)
            .replace("@@OPTICS@@", "".join(optics)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    html = render(baseline(), audit())
    if args.check:
        if OUTPUT.read_text() != html:
            raise SystemExit("Rebuild the v10 review")
    else:
        OUTPUT.write_text(html)
