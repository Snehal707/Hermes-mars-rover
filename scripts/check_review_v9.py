"""Verify all portable viewer states in offline Chromium."""
from playwright.sync_api import sync_playwright
from build_v9 import OUTPUT, render
from replay_delay import audit


def check_delays(page):
    pending = {str(r["seed"]): r for r in audit()["rows"]}
    for i, button in enumerate(page.locator("#modes button").all()):
        button.click()
        seeds = page.locator("#run option").evaluate_all("options => options.map(x=>x.value)")
        assert len(seeds) == (10, 2, 2)[i]
        for seed in seeds:
            row = pending.pop(seed)
            page.select_option("#run", seed)
            assert page.get_attribute("#record", "href").endswith("/" + row["file"])
            assert page.inner_text("#interval") == f'{row["actual_s"]:.3f} s'
            states = page.evaluate("""() => [...document.querySelectorAll('#timeline button')].map(b=>{
                b.click();return [$('state').textContent,$('decision').textContent]
            })""")
            labels = [label for state, label in states]
            assert labels[0] == "Obstacle inside one metre"
            assert ("Permission has expired" in labels) == (row["mode"] == "expired")
            if row["recovered"]:
                assert [s for s, _ in states[-5:]] == ["READY", "READY", "DRIVING", "STOP COMMAND", "AT REST"]
                assert all(s == "LOCKED" for s, _ in states[:-5])
                assert labels[-6] == "Acknowledgement alone fails"
            else:
                assert all(s == "LOCKED" for s, _ in states)
                assert labels[-1] == "Nobody responds"
            assert page.is_disabled("#next")
    assert not pending
    page.click("#auto")
    page.locator("#timeline button:nth-child(2)[aria-pressed=true]").wait_for()
    page.click("#auto")
    page.click("#prev")
    assert page.is_disabled("#prev")
    page.click("#next")
    page.click("#auto")
    page.locator("nav button").first.click()
    assert page.evaluate("playback === 0")


def main():
    assert OUTPUT.read_text() == render()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.context.set_offline(True)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
        page.set_default_timeout(6000)
        page.goto(OUTPUT.as_uri()+"#delays")
        assert page.is_visible("#delays")
        check_delays(page)
        for width in (1440, 1280, 1024, 768, 390, 320):
            page.set_viewport_size({"width": width, "height": 940})
            for i, button in enumerate(page.locator("nav button").all()):
                button.click()
                assert page.locator("section").nth(i).is_visible()
                if i == 0:
                    for case in page.locator("#cases button").all():
                        case.click()
                    assert page.inner_text("#verdict") == "Unsafe approval"
                    page.click("#start")
                    assert page.is_visible("#delays")
                if i == 1:
                    for mode in page.locator("#modes button").all():
                        mode.click()
                        page.locator("#timeline button").last.click()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
                if i == 2:
                    for delay in ("30", "65", "0"):
                        page.select_option("#delay", delay)
                        assert "Rest observed" in page.inner_text("#graphs")
                if i == 3:
                    assert page.locator("tbody tr").count() == 100
                    page.check("#onlyLate")
                    assert page.locator("tbody tr").count() == 12
                    page.uncheck("#onlyLate")
                if i == 4:
                    for seed in page.locator("section:visible button").all():
                        seed.click()
                        assert "Unsafe approval" in page.inner_text("#perception")
                if i == 6:
                    for state in page.locator("#steps button").all():
                        state.click()
                        page.evaluate('document.getElementById("frame").decode()')
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), (width, i)
        assert not errors, errors
        print("14 delay replays, seven views, six widths, no external requests.")
        browser.close()


if __name__ == "__main__":
    main()
