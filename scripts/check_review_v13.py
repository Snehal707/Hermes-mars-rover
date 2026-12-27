"""Exercise the bundled viewer with Chromium offline, including the archived controls."""

import json
from playwright.sync_api import sync_playwright
from build_v13 import OUTPUT, FOLDER, render, payload, load


def run():
    rows = json.loads((FOLDER / "audit.json").read_text())
    assert OUTPUT.read_text() == render(payload(rows))
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.context.set_offline(True)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "request",
            lambda r: errors.append(r.url) if not r.url.startswith("file:") else None,
        )
        page.goto(OUTPUT.as_uri())
        for width in (1440, 1280, 1024, 768, 390, 320):
            page.set_viewport_size(dict(width=width, height=920))
            for section in (
                "replay",
                "sensors",
                "brakes",
                "handoff",
                "vacuum",
                "evidence",
            ):
                page.click(f'nav a[href="#{section}"]')
                page.wait_for_selector("#" + section + ":visible")
                assert page.evaluate("document.body.scrollWidth<=innerWidth"), (
                    width,
                    section,
                )
                assert not page.evaluate(
                    "document.body.innerText.match(/undefined|NaN/) !== null"
                )
                if section == "replay":
                    page.select_option("#recording", "film0")
                    page.click("#play")
                    page.wait_for_timeout(350)
                    assert page.evaluate("frame>0")
                    page.click("#prev")
                    page.click("#next")
                    page.click("#movie")
                    page.wait_for_selector("#video:visible")
                    page.click("#close")
                if section == "handoff":
                    assert page.is_disabled("#arm")
                    page.click("#ack")
                    assert page.is_enabled("#arm")
                    page.click("#arm")
                    assert "stationary" in page.inner_text("#latch")
                    page.click("#reset")
                if section == "evidence":
                    page.select_option("#result", "incomplete")
                    assert page.locator("#logs tr").count() == sum(
                        not r["complete"] for r in rows
                    )
                    page.select_option("#result", "breach")
                    assert page.locator("#logs tr").count() == sum(
                        any(c.get("held") == False for c in r.get("items", []))
                        for r in rows
                    )
                    page.select_option("#result", "")
                    page.fill("#search", "!unknown")
                    assert not page.locator("#logs tr").count()
                    page.fill("#search", "")
                    assert page.locator("#logs tr").count() == len(rows)
        page.set_viewport_size(dict(width=1350, height=920))
        for selector in (
            "#recording",
            "#angle",
            "#scene",
            "#blind",
            "#kind",
            "#intrusion",
            "#seed",
            "#body",
            "#speed",
            "#brake",
            "#oldBody",
            "#oldGap",
            "#operator",
            "#operatorRun",
            "#transfer",
            "#group",
            "#result",
        ):
            page.evaluate(
                """s=>{
                const el=document.querySelector(s);
                for(const v of Array.from(el.options,x=>x.value)){
                  el.value=v; el.dispatchEvent(new Event("change"));
                  if(el.closest("section").textContent.match(/undefined|NaN/))throw Error(s);
                }
            }""",
                selector,
            )
        for mode in ("crossing", "late"):
            page.evaluate(
                "v=>{const kindSelect=document.getElementById('kind');kindSelect.value=v;changeKind()}",
                mode,
            )
            assert page.locator("#intrusion option").count() == 25
        page.evaluate("""()=>{
          for(const key of recorded){
            $("recording").value=key;loadFilm();
            for(let i=0;i<film.length;i++) draw(i);
          }
        }""")
        assert page.evaluate("recorded.length") == 6
        # Check the displayed time and trace against raw samples. Camera
        # synchronization can legitimately end before measured wheel rest.
        for row in rows:
            if not row["complete"] or not row["name"].startswith("film"):
                continue
            raw = load(FOLDER / "trials" / row["file"])
            samples = [s for s in raw["samples"] if "vx" in s]
            rest_seq = max(i["rest_seq"] for i in row["items"] if i["starts"])
            rest = next(s["sim"] for s in samples if s["seq"] == rest_seq)
            page.evaluate("k=>{$('recording').value=k;loadFilm()}", row["name"])
            assert page.evaluate("$('trace').points.length") == len(samples)
            note = page.inner_text("#clockNote")
            assert f"rest at {rest:.3f} s" in note
            last = page.evaluate("film.at(-1).time")
            assert ("end earlier" in note) == (last < rest)
            if last < rest:
                assert f"earlier at {last:.3f} s" in note
        page.click('nav a[href="#replay"]')
        page.click("#movie")
        page.wait_for_function("document.querySelector('video').readyState>=2")
        assert abs(page.evaluate("document.querySelector('video').duration") - 90) < 0.1
        page.click("#close")
        for href in page.locator("a").evaluate_all(
            "ls=>ls.map(x=>x.getAttribute('href'))"
        ):
            if href and not href.startswith("#"):
                file = (FOLDER / href.split("#")[0]).resolve()
                assert file.is_file(), href
        browser.close()
    assert not errors, errors
    print(
        "Offline viewer, 6 sections, 6 widths, match filters, controls, video and camera playback verified"
    )


if __name__ == "__main__":
    run()
