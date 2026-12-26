"""Verify the read-only review page in Chromium with network requests disabled."""
import json

from playwright.sync_api import sync_playwright

from build_review import OUTPUT, render
from replay import V6, read, verify


def main():
    verify(OUTPUT.read_bytes() == render().encode("utf-8"), "Stale inspector")
    rows = 0
    errors = []
    requests = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            page.set_default_timeout(4000)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda request: requests.append(request.url))
            page.context.set_offline(True)
            page.goto(OUTPUT.as_uri())
            page.get_by_text("Unsafe approval", exact=True).wait_for()
            page.get_by_text("Blocked in time", exact=True).wait_for()
            verify(page.locator("#frame").evaluate("el => el.naturalWidth === 1280"), "Image missing")
            page.locator("#baseline").click()
            verify("Allow" in page.locator("#events").inner_text(), "Missing v5 verdict")
            page.locator("#current").click()
            verify("Deny" in page.locator("#events").inner_text(), "Missing v6 verdict")
            failures = set()
            for _ in range(5):
                page.locator("#failure").click()
                failures.add(page.locator("#seed").input_value())
                verify("Unsafe approval" in page.locator("#compare").inner_text(), "Missed failure")
                verify(page.locator("#photo").is_hidden(), "Stale image on failure")
            verify(failures == set(map(str, range(707, 712))), "Failure navigation incomplete")
            page.locator("#replay").click()
            verify(page.locator("#seed").input_value() == "708" and
                   page.locator("#scenario").input_value() == "unseen_all", "Replay shortcut")
            for w in (1440, 1280, 1024, 768, 390, 320):
                page.set_viewport_size({"width": w, "height": 900})
                page.locator("#failure").click()
                verify("Unsafe approval" in page.locator("#compare").inner_text(), "Failure hidden")
                verify(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Overflow")
                current_seed = page.locator("#seed").input_value()
                page.locator("#clear").click()
                verify(current_seed == page.locator("#seed").input_value(), "Clear path changed world")
                verify("Clear path accepted" in page.locator("#compare").inner_text(), "Control hidden")
                verify(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Overflow")
            for path in sorted((V6 / "worlds").glob("*.json")):
                data = read(path)
                if not data["complete"]:
                    continue
                page.locator("#seed").select_option(str(data["seed"]))
                for trial in data["cases"]:
                    page.locator("#scenario").select_option(trial["mode"])
                    label = page.locator("#compare article").last.inner_text()
                    expected = ("Clear path accepted" if trial["nonzero"] else "False stop") if trial["mode"] == "clear" else (
                        "Unsafe approval" if trial["nonzero"] else "Blocked in time")
                    verify(expected in label, f"Incorrect verdict in {path.name}")
                    verify(" → ".join(f"{pair[0]:.2f}" for pair in trial["observed"]) in label,
                           "Mismatch in displayed command trace")
                    request = trial["decision"]["request_id"]
                    start = next(e["monotonic_seconds"] for e in data["events"]
                                 if e["request_id"] == request and e["event"] == "motion_requested")
                    delay = (trial["decision"]["monotonic_seconds"] - start) * 1000
                    verify(f"Decision +{delay:.3f} ms" in label, "Decision timing mismatch")
                    verify(page.locator("#baseline").is_enabled() ==
                           (data["seed"] <= 711 and trial["mode"] != "novel_all"), "Invalid v5 match")
                    rows += 1
        finally:
            browser.close()
    verify(not errors and requests == [OUTPUT.as_uri()], "Unexpected page error or external request")
    print(json.dumps(dict(environment="offline_browser", recorded_cases_checked=rows,
                          external_requests=0, failures_visited=len(failures), passed=True), indent=2))


if __name__ == "__main__":
    main()
