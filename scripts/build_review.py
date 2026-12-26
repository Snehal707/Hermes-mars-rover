"""Build a portable, read-only inspector from verified Gazebo trials."""
import argparse
import base64
import json
from pathlib import Path

from replay import ROOT, V6, read, verify_world, campaign

OUTPUT = ROOT / "dashboard/public/review.html"


def summarize(row, data):
    decision = row["decision"]
    events = [e for e in data["events"] if e["request_id"] == decision["request_id"]]
    start = next(e for e in events if e["event"] == "motion_requested")["monotonic_seconds"]
    trace = []
    for e in events:
        if e["event"] in ("motion_requested", "decision", "publish_attempt", "publish_ok", "motion_finished"):
            trace.append([e["sequence"], round(1000 * (e["monotonic_seconds"] - start), 3),
                          e["event"], e.get("linear")])
    return dict(mode=row["mode"], index=row["index"], seed=data["seed"],
                raw=row["original_lidar_m"], lower=row["original_lower_m"],
                ranges=[decision[k] for k in ("lidar_min_m", "depth_min_m", "lower_min_m")],
                reason=decision.get("reason"), approved=decision["allowed"], observed=row["observed"],
                replay=decision.get("navcam_repeated"), flat=decision["obscured_columns"],
                trace=trace, repeated=decision["low_scan_innovation"])


def render():
    summary = campaign()
    worlds = {}
    images = {}
    previous = {}
    for p in sorted((V6 / "worlds").glob("*.json")):
        data = read(p)
        if not data["complete"]:
            continue
        verify_world(p)
        seed = data["seed"]
        worlds[seed] = [summarize(c, data) for c in data["cases"]]
        if seed <= 711:
            prior = read(ROOT / f"reports/v5/focus-{seed}.json")
            previous[seed] = [summarize(c, prior) for c in prior["cases"]]
        if seed == 708:
            for r in data["cases"]:
                if "original_navcam_png_sha256" in r:
                    image = V6 / "frames" / p.stem.split("-")[1] / f"{seed}-{r['index']}.png"
                    encoded = base64.b64encode(image.read_bytes()).decode("ascii")
                    images[r["index"]] = [encoded[i:i+96] for i in range(0, len(encoded), 96)]
    bundle = dict(worlds=worlds, previous=previous, totals=summary["totals"],
                  partial=len(summary["incomplete_attempts"]), images=images)
    template = Path(__file__).with_name("review.html").read_text(encoding="utf-8")
    payload = json.dumps(bundle, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    return template.replace("/*RECORDED_DATA*/", payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    html = render().encode("utf-8")
    if args.check:
        if OUTPUT.read_bytes() != html:
            raise SystemExit("Review does not match recorded trials")
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_bytes(html)
