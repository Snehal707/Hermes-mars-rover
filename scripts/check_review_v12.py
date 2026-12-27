"""Exercise the plain local file with all network access disabled."""

import json
import re
from playwright.sync_api import expect, sync_playwright
from build_v12 import AUDIT, OUTPUT, render


def main():
    assert OUTPUT.read_text() == render()
    audit = json.loads(AUDIT.read_text())
    widths = [1440, 1280, 1024, 768, 390, 320]
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.context.set_offline(True)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
        page.set_default_timeout(4000)
        page.goto(OUTPUT.as_uri())
        for width in widths:
            page.set_viewport_size({"width": width, "height": 940})
            for robot in ("rover", "vacuum"):
                page.select_option("#robot", robot)
                assert page.locator("#distance option").count() == 5
                for mm in (1050, 1020, 1010, 1002, 1000):
                    page.select_option("#distance", f"{mm / 1000:g}")
                    assert page.locator("#plot polyline").count() == (2 if mm == 1020 else 1)
                    name = f"{robot}_late_{mm}"
                    row = next(r for r in audit["terrain"]["rows"] if r["name"] == name)
                    assert page.get_attribute("#raw", "href") == row["path"]
                    assert page.get_attribute("#verdict", "class") == (
                        "held" if row["cases"][0]["gap_m"] >= 1 else "bad"
                    )
                    assert not {"NaN", "undefined"} & set(page.inner_text("#instrument").split())
                    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    page.press("#time", "Home")
                    assert page.inner_text("#stamp") == "0 ms"
                    page.press("#time", "End")
                    assert page.inner_text("#phase") == "At rest"
                    assert page.evaluate(
                        "get('depth').getContext('2d').getImageData(0,0,160,96).data.some(v=>v>0)"
                    )
            page.press("#time", "Home")
            page.click("#play")
            expect(page.locator("#play")).to_have_text("Pause")
            expect(page.locator("#time")).to_have_value(re.compile(r"^[1-9]\d*$"))
            assert page.evaluate("playing && +get('time').value < duration")
            page.click("#play")
            assert page.inner_text("#play") == "Play"
            for value in ("rover", "vacuum", "grade", "short", "missed", "all"):
                page.select_option("#filter", value)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                if value == "all":
                    assert page.locator("#trials tr").count() == len(audit["terrain"]["rows"])
            for disclosure in page.locator("details summary").all():
                disclosure.click()
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert page.locator("#repeats tr").count() == len(audit["isolated"]["rows"])
            assert page.locator("#failed tr").count() == sum(len(v["incomplete"]) for v in audit.values())
            for disclosure in page.locator("details summary").all():
                disclosure.click()
            assert page.locator("#loss tr").count() == len(audit["loss"]["rows"])
            for href in page.locator("a").evaluate_all("links=>links.map(a=>a.getAttribute('href'))"):
                if href.startswith("#"):
                    assert page.locator(href).count()
                else:
                    target = (OUTPUT.parent / href).resolve()
                    assert target.is_relative_to(OUTPUT.parents[2]) and target.is_file(), href
        browser.close()
        assert not errors, errors
    print("V12 passed offline at six widths, both profiles and all ten insertion replays.")


if __name__ == "__main__":
    main()
