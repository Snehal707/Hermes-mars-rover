"""Build an offline comparison view from the replayed audit."""

import argparse
import json
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1] / "reports/v14"


def render(data):
    source = Path(__file__).with_name("v14.html").read_text()
    return source.replace(
        "/*AUDIT*/",
        json.dumps(data, allow_nan=False, separators=(",", ":")).replace(
            "<", "\\u003c"
        ),
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--check", action="store_true")
    out = REPORT / "review.html"
    html = render(json.loads((REPORT / "audit.json").read_text()))
    if cli.parse_args().check:
        if html != out.read_text():
            raise SystemExit("v14 viewer differs from audit")
    else:
        out.write_text(html)
