"""Exercise the published walkthrough locally, without network access."""
import time
from playwright.sync_api import sync_playwright
from build_site_v10 import OUTPUT, render


def wait_until(page, expression):
    deadline = time.monotonic()+5
    while not page.evaluate(expression):
        if time.monotonic() >= deadline:
            raise AssertionError(expression)
        page.wait_for_timeout(40)


def main():
    assert OUTPUT.read_text() == render()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.context.set_offline(True)
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
        page.goto(OUTPUT.as_uri())
        assert page.locator("#seed option").count() == 100
        for w in (1440, 1024, 768, 600, 390, 320):
            page.set_viewport_size(dict(width=w, height=875))
            page.select_option("#seed", "1000")
            page.locator("#late").check()
            assert page.locator("#seed option").count() == 12
            assert page.locator("#seed").input_value() == "1010"
            assert "215.0 ms" in page.inner_text("#v8") and "20.0 ms" in page.inner_text("#v10")
            page.locator("#next").press("Enter")
            assert page.locator("#seed").input_value() == "1012"
            page.locator("#prev").press("Enter")
            page.locator("#late").uncheck()
            page.locator("#scrub").press("Home")
            assert page.locator("#graph circle").count() == 0
            page.locator("#scrub").press("End")
            assert page.locator("#graph circle").count() > 0
            for mode, count, label in (("clear", "1", "Clear path"), ("offset", "1", "Unsafe"),
                                       ("hidden", "0", "Stopped")):
                page.locator(f"[data-mode={mode}]").click()
                assert page.inner_text("#starts") == count and label in page.inner_text("#verdict")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), w
        page.select_option("#seed", "1094")
        page.reload()
        assert "missed" in page.inner_text("#results")
        page.locator("#play").click()
        wait_until(page, "document.querySelector('#scrub').valueAsNumber < 1200")
        page.locator("#play").click()
        assert page.inner_text("#play") == "Play slowly"
        page.locator("#watch").click()
        assert page.locator("dialog").is_visible()
        if page.evaluate("""!!document.querySelector("video").canPlayType('video/mp4; codecs="avc1.640028"')"""):
            wait_until(page, "document.querySelector('video').currentTime > 0")
            assert page.evaluate("document.querySelector('video').duration") == 90
            print("90-second playback verified")
        else:
            print("Browser lacks AVC playback. Check the H.264 file separately.")
        page.keyboard.press("Escape")
        assert not page.locator("dialog").is_visible()
        wait_until(page, "document.querySelector('video').paused")
        page.goto(OUTPUT.as_uri()+"#delays")
        page.wait_for_url("**/v9.html#delays")
        assert not errors, errors
        browser.close()
        print("Passed six widths, sample controls, hazard cases, share links, dialog and v9 redirect")


if __name__ == "__main__":
    main()
