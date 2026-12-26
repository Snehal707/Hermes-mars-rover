"""Validate every request and the offline comparison at phone, tablet and laptop sizes."""
import argparse
from pathlib import Path
import json
from playwright.sync_api import sync_playwright
from build_v7 import OUTPUT, render, records
from scripts.score_evidence import verify


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshot", type=Path)
    args = parser.parse_args()
    verify(OUTPUT.read_text() == render(), "stale v7 viewer")
    requests, errors = [], []
    trials = records()
    widths = [1440, 1280, 1024, 768, 390, 320]
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(4000)
        page.context.set_offline(True)
        page.on("request", lambda r: requests.append(r.url))
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(OUTPUT.as_uri())
        if args.screenshot:
            page.set_viewport_size({"width": 1440, "height": 960})
            page.screenshot(path=args.screenshot, full_page=True)
        for w in widths:
            page.set_viewport_size(dict(width=w, height=800))
            for button in page.locator("#actions button").all():
                button.click()
                verify(button.get_attribute("aria-pressed") == "true", "shortcut mismatch")
                verify(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"overflow {w}")
        for trial in trials:
            page.locator("#seed").select_option(str(trial["seed"]))
            page.locator("#mode").select_option(trial["mode"])
            strings = page.locator("#verdicts code").all_text_contents()
            verify(strings[-1] == " → ".join(f"{v:.2f}" for _, v in trial["observed"]), "trace mismatch")
            verify(page.locator("#trace i").count() == len(trial["observed"]), "missing commands")
            verify(page.locator("#file").text_content() == trial["file"], "wrong source")
            if "v6" in trial:
                verify(strings[0] == " → ".join(f"{v:.2f}" for v in trial["v6"]), "wrong baseline")
            if trial["mode"] == "novel_all":
                verify(page.locator("#verdicts h2").last.inner_text() == (
                    "Unsafe approval" if trial["moved"] else "Blocked in time"), "incorrect safety outcome")
        browser.close()
    verify(not errors and requests == [OUTPUT.as_uri()], "offline integrity")
    print(json.dumps(dict(environment="offline_browser", widths=widths, requests_checked=len(trials),
                          external_requests=0, passed=True), indent=2))


if __name__ == "__main__":
    main()
