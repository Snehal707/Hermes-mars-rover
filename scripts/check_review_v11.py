"""Offline Chromium test of every profile, speed, graph and local evidence link."""
from pathlib import Path
from playwright.sync_api import sync_playwright
from build_v11 import OUTPUT, render


def main():
    assert render() == OUTPUT.read_text()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        p = browser.new_page()
        p.context.set_offline(True)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
        p.goto(OUTPUT.as_uri())
        p.set_default_timeout(4000)
        widths = [1440, 1280, 1024, 768, 390, 320]
        for width in widths:
            p.set_viewport_size({"width": width, "height": 960})
            for i, button in enumerate(p.locator("nav button").all()):
                button.click()
                assert p.locator("tbody tr").count() == 32
                for mode, size in (("intrusion", 1), ("reserve", 1), ("fixed", 6), ("approach", 6)):
                    p.select_option("#scenario", mode)
                    assert p.locator("#conditions option").count() == size
                    for index in range(size):
                        p.select_option("#conditions", str(index))
                        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, i, mode)
                        assert p.get_attribute("#margin", "class") == ("bad" if mode == "intrusion" else "ok")
                        assert p.locator("svg polyline").count() == 2
                        assert not any(word in p.inner_text("article") for word in ("NaN", "undefined"))
                        p.locator("#time").press("Home")
                        assert p.inner_text("#sample").startswith("0 ms")
                        assert (OUTPUT.parent/p.get_attribute("#raw", "href")).is_file()
                for href in p.locator("a").evaluate_all("a=>a.map(x=>x.getAttribute('href'))"):
                    assert (OUTPUT.parent/Path(href)).is_file(), href
        assert not errors, errors
        print("Both profiles, 28 traces and all local links passed at six widths.")
        browser.close()


if __name__ == "__main__":
    main()
