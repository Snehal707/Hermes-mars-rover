"""Browser regression checks. Serve a private QA export on loopback only."""

import argparse
import functools
import http.server
import threading
from pathlib import Path
from urllib.parse import unquote

from playwright.sync_api import sync_playwright


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle(self):
        try:
            super().handle()
        except ConnectionError:
            pass


def check(root, pictures):
    with (
        http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Handler, directory=str(root))
        ) as server,
        sync_playwright() as pw,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "response",
            lambda r: errors.append((r.status, r.url)) if r.status >= 400 else None,
        )
        base = f"http://127.0.0.1:{server.server_port}/"
        page.on(
            "request",
            lambda r: errors.append(r.url) if not r.url.startswith(base) else None,
        )
        page.set_default_timeout(6500)
        # The default is light regardless of the device preference.
        for preference in ("dark", "light"):
            page.emulate_media(color_scheme=preference)
            page.goto(base)
            assert not page.evaluate(
                'document.documentElement.classList.contains("dark")'
            )
            assert page.inner_text("#theme") == "Dark mode"
            page.click("#theme")
            assert page.evaluate('document.documentElement.classList.contains("dark")')
            assert page.inner_text("#theme") == "Light mode"
            page.reload()
            assert not page.evaluate(
                'document.documentElement.classList.contains("dark")'
            )
        assert not errors, errors
        if page.locator("#draft").count():
            assert page.evaluate(
                "Object.keys(evidence.probes).length === 0 && evidence.access.length === 0 && evidence.array.length === 0 && evidence.repeat.length === 0 && evidence.fresh.length === 0 && evidence.supplemental.length === 0 && Object.keys(evidence.availability).length === 0"
            )
            for item in (
                "repeatStudy",
                "beamStudy",
                "pointStudy",
                "cellStudy",
                "loadStudy",
            ):
                assert page.locator("#" + item).evaluate("node => node.hidden")
            assert not (root / "repeat-ledger.json").exists()
            assert not (root / "reports/v15").exists()
            assert not any(root.glob("demo-v15.*"))
            assert page.locator("#video").get_attribute("src") == "demo-v14.mp4"
        ids = page.locator("article").evaluate_all("a=>a.map(e=>e.id)")
        assert len(ids) == page.locator("nav a").count() == 12

        def route(id):
            page.evaluate("id=>location.hash=id", id)
            page.wait_for_selector("article#" + id + ":visible")
            assert page.locator("article:visible").count() == 1

        def widths(width, id):
            assert page.evaluate("document.body.scrollWidth<=innerWidth"), (width, id)
            assert not page.evaluate("/undefined|NaN/.test(document.body.innerText)"), (
                id
            )

        for width in (1440, 1280, 1024, 768, 390, 320):
            page.set_viewport_size(dict(width=width, height=920))
            for dark in [False, True]:
                if (
                    page.evaluate('document.documentElement.classList.contains("dark")')
                    != dark
                ):
                    page.click("#theme")
                for id in ids:
                    route(id)
                    widths(width, id)
                    if (
                        pictures
                        and width in (1440, 390)
                        and id in ("incident", "overview")
                        and dark == (width == 390)
                    ):
                        page.screenshot(path=pictures / f"{id}-{width}.jpg")
            if width < 921:
                page.click("#menu")
                page.click('nav a[href="#perception"]')
                assert page.get_attribute("#menu", "aria-expanded") == "false"
            route("perception")
            for body in ("rover", "vacuum"):
                page.select_option("#vehicle", body)
                if page.locator("#draft").count():
                    assert page.locator("#supplement").is_hidden()
                else:
                    assert page.locator("#laneResults tbody tr").count() == 2
                    assert page.locator("#clearOutcomes tbody tr").count() >= 2
                assert ("8.050" if body == "rover" else "10.925") in page.inner_text(
                    "#near"
                )
                assert page.locator("#comparison tbody tr").count() == 5
            route("braking")
            for body in ("vacuum", "rover"):
                page.select_option("#benchBody", body)
                for brake in ["0.25", "0.5"]:
                    page.select_option("#decel", brake)
                    assert page.locator("#speeds .bar").count() == 6
                    assert page.locator("#insertions tbody tr").count() == 8
            route("handoff")
            assert page.is_disabled("#arm")
            page.click("#ack")
            assert "still locked" in page.inner_text("#latch")
            page.click("#arm")
            assert "stationary" in page.inner_text("#latch")
            page.click("#reset")
            route("evidence")
            widths(width, "evidence")
            assert not errors, errors[:3]
        route("architecture")
        assert page.locator("#safetyQuestions a").count() == 4
        assert "0.78 m" in page.inner_text("#flowOutcome")
        for i, topic in enumerate(
            ("incident", "perception", None, "intervention", "handoff")
        ):
            page.select_option("#flow", index=i)
            assert page.locator("#pipeline li").count() == 5
            assert page.inner_text("#flowOutcome").strip()
            if topic:
                assert page.get_attribute("#flowEvidence", "href") == "#" + topic
            else:
                assert page.locator("#flowEvidence").is_hidden()
        route("incident")
        page.evaluate("""()=>{for(const k of recorded){
        $('recording').value=k;loadFilm();for(let i=0;i<film.length;i++){draw(i);if($('seek').value!=i)throw Error(k)}}
        if(recorded.length!==6)throw Error('missing film');draw(0)}""")
        page.click("#play")
        page.wait_for_timeout(1250)
        assert page.evaluate("frame>0")
        page.click("#prev")
        page.click("#next")
        route("intervention")
        page.evaluate(
            """()=>{for(const o of $('seed').options){$('seed').value=o.value;stopping();if($('stopPair').innerText.match(/NaN|undefined/))throw Error('seed')}}"""
        )
        page.click("#emergencyLink")
        assert page.evaluate('rowFor(val("recording")).mode==="emergency"')
        route("handoff")
        page.evaluate(
            """()=>{for(const o of $('operator').options){$('operator').value=o.value;changeOperator();for(const r of $('operatorRun').options){$('operatorRun').value=r.value;response()}}}"""
        )
        route("evidence")
        page.fill("#search", "unknown_file_000")
        assert page.inner_text("#matches") == "No matching files"
        page.fill("#search", "")
        page.click("#more")
        page.click("#back")
        page.select_option("#version", "14")
        page.select_option("#state", "Incomplete / failed")
        assert page.locator("#files tbody tr").count() > 0
        page.locator("#evidence summary").click()
        page.check("#failed")
        assert page.locator("#attempts tbody tr").count() == 29
        page.uncheck("#failed")
        if not page.locator("#draft").count():
            route("handoff")
            assert page.is_visible("#recoveryStudy")
            assert page.get_attribute("#recoveryLog", "href").startswith(
                "reports/v15/reference/rover_receiver-"
            )
            for mode, starts in [("receiver", 0), ("upstream", 3)]:
                route("overview")
                page.click(f'[data-mode="{mode}"]')
                page.wait_for_selector("#pointStudy:visible")
                assert str(starts) + " unsafe starts" in page.inner_text(
                    "#pointSummary"
                )
            route("reproduce")
            assert page.locator("#cohorts tbody tr").count() == 3
            assert page.locator("#verification tbody tr").count() == 15
            page.check("#shortOnly")
            count = 0
            for version in range(1, 16):
                page.select_option("#repeatVersion", str(version))
                count += page.locator("#repeatDetails tbody tr").count()
            assert count == 18, count
        for href in page.locator("a").evaluate_all(
            'els=>els.map(e=>e.getAttribute("href"))'
        ):
            if href.startswith("#"):
                assert page.locator(href).count() == 1, href
            elif not href.startswith("https://github.com/Snehal707/Hermes-mars-rover/"):
                assert (root / unquote(href.split("#")[0])).is_file(), href
        for path in page.evaluate("files.map(r=>r[1])"):
            assert (root / path).is_file(), path
        route("overview")
        page.evaluate(
            'async()=>{const v=$("video");v.muted=true;v.textTracks[0].mode="hidden";await v.play()}'
        )
        page.wait_for_timeout(1500)
        assert page.evaluate(
            '$("video").currentTime>0 && $("video").textTracks[0].cues.length===($("video").src.endsWith("demo-v15.mp4")?21:25)'
        )
        assert not errors, errors[:3]
        browser.close()
        server.shutdown()
        print(
            "12 topics × six widths × two themes, controls, video, captions, camera frames, links and source files verified"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--pictures", type=Path)
    args = parser.parse_args()
    check(args.root, args.pictures)
