"""Exercise the data-dependent controls in an ephemeral, offline DOM.

This test never builds a release and never adds records to the QA site.
"""

import hashlib
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def check(qa):
    js = (qa / "review.js").read_text()
    ledger = json.loads((ROOT / "reports/v15/array.json").read_text())
    assert (
        ledger["ready"]
        and len(ledger["counts"]) == 12
        and set(ledger["counts"].values()) == {3}
    )
    rows = ledger["attempts"]
    access = json.loads((ROOT / "reports/v15/cell.json").read_text())["access"]
    assert access["ready"] and len(access["counts"]) == 8
    contacts = access["attempts"]
    markup = (qa / "index.html").read_text()
    sections = "".join(
        markup[markup.index('<section id="' + s + '"') :].split("</section>", 1)[0]
        + "</section>"
        for s in ("beamStudy", "pointStudy", "cellStudy", "loadStudy")
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda req: errors.append(req.url))
        page.set_content(
            '<!DOCTYPE html><html><body><main><label>Vehicle<select id="vehicle"><option value="rover">Mars rover</option><option value="vacuum">Indoor vacuum</option></select></label>'
            + sections
            + "</main></body></html>"
        )
        page.add_style_tag(content=(qa / "review.css").read_text())
        functions = js[js.index("function arrayLog") : js.index("function matrix")]
        utils = "\n".join(
            line
            for line in js.splitlines()
            if line.startswith(
                (
                    "const $=",
                    "const listen=",
                    "const val=",
                    "const fmt=",
                    "const result=",
                    "const esc=",
                )
            )
        )
        helper = js[js.index("function table(") : js.index("const get=n=>")]
        page.add_script_tag(
            content='"use strict";const evidence={};\n'
            + utils
            + "\n"
            + helper
            + "\n"
            + functions
            + '\nlisten("vehicle",beamReview);beamReview();'
        )
        assert not errors, errors
        assert page.locator("section:visible").count() == 0
        page.evaluate("rows=>{evidence.array=rows;beamReview();loadReview()}", rows)
        assert not page.locator("#cellStudy").is_visible()
        page.evaluate("rows=>{evidence.access=rows;cellReview()}", contacts)
        assert not page.locator("#pointStudy").is_visible()
        studies = json.loads((ROOT / "reports/v15/probe.json").read_text())
        probes = {k: studies[k]["attempts"] for k in ("scatter", "reference")}
        page.evaluate("p=>{evidence.probes=p;pointReview()}", probes)
        links = set()
        for width in (320, 390, 768, 1024, 1280, 1440):
            page.set_viewport_size(dict(width=width, height=900))
            for dark in (True, False):
                page.evaluate(
                    "d=>document.documentElement.classList.toggle('dark',d)", dark
                )
                for vehicle in ("rover", "vacuum"):
                    page.select_option("#vehicle", vehicle)
                    for mode, expected in (
                        ("normal", "Open"),
                        ("stuck", "Disagreement"),
                        ("offline", "Stale"),
                        ("common", "Closed"),
                    ):
                        page.select_option("#cellMode", mode)
                        cells = page.locator("#cellResults tbody tr").all_inner_texts()
                        assert len(cells) == 3
                        outcome = "Unsafe start" if mode == "common" else "Completed"
                        assert all(
                            expected in s and outcome in s and " ms" in s for s in cells
                        )
                        links.update(
                            page.locator("#cellResults a").evaluate_all(
                                'ls=>ls.map(a=>a.getAttribute("href"))'
                            )
                        )
                    for mode, ref, action in (
                        ("point", "Off", "No start"),
                        ("drop", "Off", "Unsafe start"),
                        ("intact", "Passed", "No start"),
                        ("receiver", "Failed", "No start"),
                        ("upstream", "Passed", "Unsafe start"),
                    ):
                        page.select_option("#pointMode", mode)
                        cells = page.locator("#pointResults tbody tr").all_inner_texts()
                        expected = [
                            r
                            for group in probes.values()
                            for r in group
                            if r["name"] == vehicle + "_" + mode and r["complete"]
                        ]
                        assert len(cells) == len(expected) and len(cells) >= 3
                        assert all(
                            ref in s and action in s and " ms" in s and " m m" not in s
                            for s in cells
                        )
                        links.update(
                            page.locator("#pointResults a").evaluate_all(
                                'ls=>ls.map(a=>a.getAttribute("href"))'
                            )
                        )
                    for scene in ("displaced", "concealed", "omitted"):
                        page.select_option("#beamScene", scene)
                        cells = page.locator("#beamResults tbody tr")
                        assert cells.count() == 3
                        expected = {
                            "omitted": "Unsafe start",
                            "concealed": "Beam array",
                            "displaced": "Geometry mismatch",
                        }[scene]
                        assert all(expected in r for r in cells.all_inner_texts())
                        links.update(
                            page.locator("#beamResults a").evaluate_all(
                                'ls=>ls.map(a=>a.getAttribute("href"))'
                            )
                        )
                for delay in ("25", "65", "110"):
                    page.select_option("#loadDelay", delay)
                    assert page.locator("#loadResults tbody tr").count() == 6
                    assert " ms" in page.locator("#loadResults").inner_text()
                    links.update(
                        page.locator("#loadResults a").evaluate_all(
                            'ls=>ls.map(a=>a.getAttribute("href"))'
                        )
                    )
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert not page.evaluate(
                    "/undefined|NaN/.test(document.body.innerText)"
                )
        page.locator("#beamScene").press("Home")
        page.wait_for_function(
            "document.querySelector('#beamResults').innerText.includes('Beam array')"
        )
        page.locator("#loadDelay").press("Home")
        assert page.input_value("#loadDelay") == "25"
        point_links = {
            f"reports/v15/{k}/" + r["file"]: r["sha256"]
            for k, items in probes.items()
            for r in items
            if r["complete"]
        }
        for name, digest in point_links.items():
            assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest
        assert links == set(point_links) | {
            "reports/v15/array/" + r["file"] for r in rows if r["complete"]
        } | {"reports/v15/access/" + r["file"] for r in contacts if r["complete"]}
        for r in contacts:
            assert (
                hashlib.sha256(
                    (ROOT / "reports/v15/access" / r["file"]).read_bytes()
                ).hexdigest()
                == r["sha256"]
            )
        for r in rows:
            assert (
                hashlib.sha256(
                    (ROOT / "reports/v15/array" / r["file"]).read_bytes()
                ).hexdigest()
                == r["sha256"]
            )
        assert not errors, errors
        browser.close()
    print(
        len(links),
        "local logs matched. Keyboard controls, six widths, two themes and absent data verified.",
    )


if __name__ == "__main__":
    check(Path(sys.argv[1]))
