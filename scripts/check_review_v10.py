"""Offline browser validation of the self-contained comparison."""
from playwright.sync_api import sync_playwright
from build_v10 import OUTPUT


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(4000)
        errors = []
        page.context.set_offline(True)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda r: errors.append(r.url) if not r.url.startswith("file:") else None)
        page.goto(OUTPUT.as_uri() + "#bad")
        assert page.locator("#seed").input_value() == "1010"
        for width in (1440, 1024, 768, 600, 390, 320):
            page.set_viewport_size({"width": width, "height": 860})
            assert page.locator("#seed option").count() == 100
            page.select_option("#seed", "1000")
            page.wait_for_function("location.hash === '#1000'")
            page.locator("#late").press("Space")
            page.wait_for_function("document.querySelector('#seed').options.length === 12")
            assert page.locator("#seed").input_value() == "1010"
            for control, target in (("next", "1012"), ("prev", "1010")):
                page.locator("#" + control).press("Enter")
                page.wait_for_function("s=>document.querySelector('#seed').value===s", arg=target)
            assert page.locator("#detail tbody tr").count() == 2
            assert page.locator("#plot svg").count() == 2
            assert "215.0 ms" in page.inner_text("#detail")
            assert page.locator("#optics strong").count() == 2
            page.locator("details summary").click()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
            page.locator("details summary").click()
            page.locator("#late").click()
        # Validate every pair, including retries and the slowest observations.
        links = page.evaluate("""() => Object.values(pairs).flatMap(pair =>
          Object.entries(pair).map(([version, r]) => {
            if (r.rest_ms > 1200 || r.zero_ms > r.rest_ms) throw Error('axis extent');
            return (version === 'v8' ? '../v8/' : '') + 'worlds/' + r.file;
          }))""")
        assert len(set(links)) == 200 and all((OUTPUT.parent/link).is_file() for link in links)
        for link in page.locator("a").all():
            target = link.get_attribute("href")
            assert target == "#1094" or (OUTPUT.parent/target).is_file()
        page.goto(OUTPUT.as_uri() + "#1099")
        page.reload()
        assert page.locator("#seed").input_value() == "1099"
        assert not errors, errors
        browser.close()
        print("Six widths, offline, keyboard, filter, URL and local file checks passed")


if __name__ == "__main__":
    main()
