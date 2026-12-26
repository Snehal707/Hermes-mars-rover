"""Offline Chromium checks for the portable review."""
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
from build_v8 import OUTPUT, render


def main():
    assert OUTPUT.read_text() == render()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        p = browser.new_page()
        p.context.set_offline(True)
        errors = []
        p.on("pageerror", lambda error: errors.append(str(error)))
        p.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
        p.goto(OUTPUT.as_uri())
        p.set_default_timeout(3000)
        for width in (1440, 1280, 1024, 768, 390, 320):
            p.set_viewport_size({"width": width, "height": 940})
            for i in range(5):
                p.locator("nav button").nth(i).click()
                assert p.locator("section").nth(i).is_visible(), (width, i)
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, i, "overflow")
                if i == 0:
                    for delay in ("30", "65", "0"):
                        p.select_option("#delay", delay)
                        assert "Rest observed" in p.inner_text("#graphs")
                    p.click("#play")
                    p.wait_for_timeout(100)
                    p.click("#play")
                    p.evaluate('document.getElementById("time").value=2000;draw()')
                elif i == 1:
                    assert p.locator("tbody tr").count() == 100
                    p.check("#onlyLate")
                    assert p.locator("tbody tr").count() == 12
                    p.uncheck("#onlyLate")
                    p.select_option("#speed", "0.08")
                    assert p.locator("tbody tr").count() == 25
                    p.select_option("#speed", "")
                elif i == 2:
                    for b in p.locator("section:visible button").all():
                        b.click()
                        assert "Unsafe approval" in p.inner_text("#perception")
                elif i == 4:
                    for b in p.locator("#steps button").all():
                        b.click()
                        p.evaluate('document.getElementById("frame").decode()')
                if len(sys.argv) == 2 and width == 1440:
                    p.screenshot(path=Path(sys.argv[1])/f"view-{i}.png")
        assert not errors, errors
        print("All five views passed at six widths, no external requests.")
        browser.close()


if __name__ == "__main__":
    main()
