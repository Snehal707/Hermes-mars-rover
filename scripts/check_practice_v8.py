"""Automated task flow only. No participant responses or human timing claims."""
import hashlib
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs/operator-practice.html"


def main():
    outcomes = []
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        for width, early in ((320, False), (1280, True)):
            page = browser.new_page(viewport=dict(width=width, height=800))
            page.context.set_offline(True)
            page.goto(PAGE.as_uri())
            page.get_by_text("Automated interface test").click()
            if not early:
                page.get_by_role("button", name="Mast readings disagree").click()
                page.click("#ack")
                assert page.is_disabled("#arm") and page.is_disabled("#drive")
                page.click("#arm")
                assert page.is_enabled("#drive")
                page.click("#drive")
            page.click("#stop")
            row = json.loads(page.inner_text("#result"))
            assert row["kind"] == "automated mock" and not row["adultConsent"]
            assert row["outcome"] == ("manual stop before drive" if early else "manual stop during drive")
            outcomes.append(dict(width=width, stop="before drive" if early else "during drive"))
            page.close()
        browser.close()
    print(json.dumps(dict(environment="automated mock", participants=0, checks=outcomes,
                          page_sha256=hashlib.sha256(PAGE.read_bytes()).hexdigest()), indent=2))


if __name__ == "__main__":
    main()
