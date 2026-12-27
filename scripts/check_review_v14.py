"""Check offline rendering, links and vehicle/attempt selection with Chromium."""

import json

from build_v14 import REPORT, render
from playwright.sync_api import sync_playwright


def check():
    audit = json.loads((REPORT / "audit.json").read_text())
    path = REPORT / "review.html"
    assert path.read_text() == render(audit)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.context.set_offline(True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda r: errors.append(r.url) if not r.url.startswith("file:") else None,
        )
        page.goto(path.as_uri())
        for width in (1440, 1280, 1024, 768, 390, 320):
            page.set_viewport_size({"width": width, "height": 880})
            for profile in ("rover", "vacuum"):
                page.select_option("#vehicle", profile)
                assert page.locator("#comparison tbody tr").count() == 5
                assert page.locator("#insertions tbody tr").count() == 8
                assert "Blocked" in page.inner_text("#tag")
                assert (
                    "host age" if profile == "rover" else "simulation age"
                ) in page.inner_text("#timeout")
                assert (
                    "8.050 mm" if profile == "rover" else "10.925 mm"
                ) in page.inner_text("#near")
                assert page.locator("#home tbody tr").count() == 6
                assert page.locator("#shortfalls tbody tr").count() == 4
                assert "10 of 12" in page.inner_text("#confirmed")
                assert "28 of 30" in page.inner_text("#confirmed")
                assert page.locator("#summary b").all_text_contents() == [
                    "8 / 10",
                    "2 / 2",
                    "38 / 42",
                    "12 / 16",
                ]
                for brake in ("0.25", "0.5"):
                    page.select_option("#decel", brake)
                    assert page.locator("#speeds .bar").count() == 6
                    assert page.evaluate("document.body.scrollWidth<=innerWidth")
                assert not page.evaluate(
                    "/undefined|NaN/.test(document.body.innerText)"
                )
            for group in ("home", "motion", "bench", "pair", "tag", "fault", ""):
                page.select_option("#group", group)
                for failed in (True, False):
                    page.set_checked("#failed", failed)
                    rows = [
                        r
                        for r in audit["attempts"]
                        if r["name"].startswith(group)
                        and not (failed and r["complete"])
                    ]
                    assert page.locator("#attempts tbody tr").count() == len(rows)
        for href in page.locator("a").evaluate_all(
            "links=>links.map(x=>x.getAttribute('href'))"
        ):
            if href.startswith("#"):
                assert page.locator(href).count() == 1
            else:
                target = (REPORT / href).resolve()
                assert target.is_relative_to(REPORT.parents[1]) and target.is_file(), (
                    href
                )
        browser.close()
        assert not errors, errors
        print(
            "Offline v14 viewer, six widths, both bodies, two decelerations, filters and links verified"
        )


if __name__ == "__main__":
    check()
