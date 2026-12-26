"""Virtual-clock checks only. No human timing observations are produced."""
import hashlib
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

PAGE = Path(__file__).resolve().parents[1]/"docs/operator-practice-v9.html"


def main():
    outcomes = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for scenario in ("before drive", "before cue", "after cue", "missed", "interrupted"):
            width = 320 if scenario in ("after cue", "before drive") else 1280
            p = browser.new_page(viewport=dict(width=width, height=780))
            p.context.set_offline(True)
            p.set_default_timeout(3000)
            p.clock.install()
            p.goto(PAGE.as_uri())
            p.clock.pause_at(p.evaluate("Date.now()+500"))
            def click(key):
                p.locator("#"+key).evaluate("b=>b.click()")
            click("begin")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if scenario != "before drive":
                p.clock.run_for(350)
                p.locator("#answers button").first.evaluate("b=>b.click()")
                assert p.is_hidden("#actions")
                click("correct")
                click("ack")
                assert p.is_disabled("#arm") and p.is_disabled("#drive")
                p.clock.run_for(4010)
                click("arm")
                click("drive")
                if scenario != "before cue":
                    for _ in range(65):
                        p.clock.run_for(100)
                        if p.locator("#alert").get_attribute("data-urgent") == "true":
                            break
                    assert "Stop now" in p.inner_text("#alert")
                    if scenario == "interrupted":
                        p.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
                    p.clock.run_for(10100 if scenario == "missed" else 720)
            if scenario != "missed":
                click("stop")
            result = json.loads(p.inner_text("#result"))
            assert result["kind"] == "automated mock" and not result["adultConsent"]
            if scenario == "after cue":
                assert result["wrongAnswers"] == 1 and result["identificationMs"] == 350
                assert 720 <= result["stopResponseMs"] <= 820 and result["ackRetainedLock"]
            else:
                assert result["stopResponseMs"] is None
            expected = {"missed": "missed stop", "interrupted": "stop after cue"}.get(scenario, "stop "+scenario)
            assert result["outcome"] == expected
            outcomes.append(scenario)
            p.close()
        browser.close()
    print(json.dumps(dict(environment="automated mock", participants=0, checks=outcomes,
                          page_sha256=hashlib.sha256(PAGE.read_bytes()).hexdigest()), indent=2))


if __name__ == "__main__":
    main()
