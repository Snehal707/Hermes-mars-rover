"""Render the local measurements into a captioned 90-second silent briefing."""

import argparse
import base64
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_v12 import AUDIT, OUTPUT, ROOT, render
from replay_v12 import FOLDER, load

FPS = 10
SCENES = [
    (
        8,
        "intro",
        "An autonomous rover is already moving when a test obstacle appears. Can it stop with a metre still clear?",
    ),
    (
        12,
        "rover",
        "V12 moved at one-sixth the earlier speed. The placement method also changed. We cannot credit the entire improvement to the camera.",
    ),
    (
        10,
        "sensing",
        "Depth pixels are projected into nine strips across the rover’s path. The gate can refuse motion even when the model origin is far away.",
    ),
    (
        10,
        "rearm",
        "The gate rejected the faster request. Acknowledgement alone kept the lock. Only authorized rearm and a new request allowed slower motion.",
    ),
    (
        10,
        "stop",
        "A zero command is only the beginning of a stop. HERMES checks the wheels and chassis for sustained rest. Timings here use the host clock.",
    ),
    (
        9,
        "vacuum",
        "The same rule protected a simulated indoor vacuum at this distance. Its drive and sensors are experimental.",
    ),
    (
        11,
        "failure",
        "At a requested one metre, the first measured gap was already too small. A separate crossing also entered inside the boundary.",
    ),
    (
        10,
        "limits",
        "Geometry information from the simulator caught two invisible obstacles. Without that information, the depth camera alone missed both.",
    ),
    (
        10,
        "verify",
        "Replay the records locally. Review blocked requests, confirmed motion, early stops and incomplete attempts. Physical braking remains unverified.",
    ),
]

CSS = """
*{box-sizing:border-box}body{overflow:hidden;background:#f6f8f6;font-family:system-ui,sans-serif}
body>header,body>footer,main>section,#instrument .chooser,#explain,#instrument>.note,.screen a,.scrub button,.chart>p.fine:last-child{display:none}
#mast,#caption,#bodyfilm{position:absolute;left:0;width:100%;padding:0 68px}
#mast{top:0;height:77px;background:#122734;color:white;display:flex;align-items:center;justify-content:space-between;font:600 19px monospace;letter-spacing:.08em}
#caption{bottom:0;height:153px;color:white;background:#122734;display:flex;align-items:center;font-size:30px;line-height:1.32}
#bodyfilm{top:77px;height:670px;display:flex;flex-direction:column;justify-content:center}
#bodyfilm h1{font-size:74px;line-height:1.09;max-width:740px}
#bodyfilm h2{font-size:55px;margin-bottom:32px}
#bodyfilm h3{font-size:28px;margin:0 0 18px}
#bodyfilm p{font-size:27px;line-height:1.39}
#bodyfilm .over{color:#00675d;font:600 22px monospace;letter-spacing:.06em;text-transform:uppercase;margin:0 0 20px}
#bodyfilm .split{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:40px}
#bodyfilm .boxes{display:grid;grid-template-columns:repeat(3,1fr);gap:36px}
#bodyfilm .boxes>div{border-top:4px solid #00675d;padding-top:26px}
#bodyfilm .boxes b{display:block;color:#00675d;font-size:48px;line-height:1.2;margin-bottom:18px}
#bodyfilm .boxes .warning{border-color:#ad391c}#bodyfilm .warning b{color:#ad391c}
#bodyfilm img{width:100%;display:block}#bodyfilm figure{margin:0}#bodyfilm figcaption{font-size:20px;margin-top:10px;color:#48606b}
#bodyfilm canvas{width:100%}#bodyfilm code{font-size:40px;padding:34px}
body.playback #instrument{display:block;padding:0;position:absolute;inset:94px 70px auto 70px}
body.playback #bodyfilm{display:none}
#instrument .chart{padding:18px 34px}.screen{padding:18px 32px}
#instrument .eyebrow,.screen small,.screen .small,.screen #phase{font-size:19px}
#instrument .fine,.numbers span,.scrub output{font-size:21px}#instrument .numbers strong{font-size:34px}
#instrument .grid{grid-template-columns:1.46fr 1fr}
#instrument #plot{height:225px}#instrument canvas{max-width:447px;margin:auto}#instrument .screen b{font-size:28px}
#instrument #cameraNote{font-size:18px}#instrument .screen{gap:10px}
#rule{position:absolute;left:0;bottom:153px;height:6px;background:#dc642e}
"""


def slides(data):
    runs = {r["name"]: r for r in data["terrain"]["rows"]}
    event = runs["rover_emergency"]["cases"][0]
    monitor = runs["rover_monitor"]["cases"][0]
    sensor = runs["rover_offset"]
    reserved = runs["rover_partial"]
    if not (
        reserved["cases"][0]["reason"] == "speed_reserve"
        and reserved["cases"][1]["status"] == "completed"
        and sensor["cases"][1]["depth_veto"]
        and all(
            not runs[p + "_invisible"]["cases"][1]["depth_veto"]
            and not runs[p + "_invisible"]["cases"][1]["starts"]
            for p in ("rover", "vacuum")
        )
    ):
        raise ValueError("Briefing requires the documented observations")
    raw = load(FOLDER / sensor["path"])
    case = raw["cases"][1]
    sensor_cloud = next(
        r["cloud"]
        for r in raw["samples"]
        if case["begin"] <= r["at"] <= case["end"]
        and r.get("adaptive_fault") == "depth_corridor"
        and r["cloud"]["digest"] in raw["frames"]
    )
    from build_v12 import raster

    pixels = raster(raw["frames"][sensor_cloud["digest"]])
    picture = base64.b64encode((ROOT / "reports/v5/exterior.png").read_bytes()).decode()

    def boxes(headline, items):
        return (
            f'<h2>{headline}</h2><div class="boxes">'
            + "".join(
                f'<div class="{kind}"><h3>{label}</h3><b>{number}</b><p>{note}</p></div>'
                for label, number, note, kind in items
            )
            + "</div>"
        )

    return {
        "intro": f"""<div class="split"><div><p class="over">Drawerrr · AI mobility safety</p>
       <h1>One metre to spare</h1><p style="margin-top:32px">HERMES checks the path before motion and verifies the stop after it.</p></div>
       <figure><img src="data:image/png;base64,{picture}"><figcaption>Six-wheel Gazebo rover · V5 archive</figcaption></figure></div>""",
        "sensing": f"""<div class="split"><div><p class="over">Before the first command</p>
       <h2>Check the surface in the path.</h2><p>Model origin shifted 2 m<br>Measured clearance {sensor["cases"][1]["gap_m"]:.3f} m<br>Camera estimate {sensor["cases"][1]["depth_m"]:.3f} m</p>
       <p style="color:#00675d;font-weight:700;margin-top:26px">Forward commands delivered · 0</p></div>
       <figure><canvas id="still" width="160" height="96"></canvas><figcaption>Recorded V12 depth · orange is near · black is no return</figcaption></figure></div>""",
        "rearm": boxes(
            "Recovery requires a fresh request.",
            [
                (
                    "01 / Restricted view",
                    "0.025 m/s",
                    "Blocked after part of the ground reference disappeared.",
                    "warning",
                ),
                (
                    "02 / Operator lock",
                    "Held",
                    "The test driver acknowledged the event and separately authorized rearm.",
                    "",
                ),
                (
                    "03 / New request",
                    "0.015 m/s",
                    "The rover moved and returned to measured rest on the slower request.",
                    "",
                ),
            ],
        ),
        "stop": boxes(
            "Command delivery and rest are separate events.",
            [
                (
                    "Emergency stop",
                    f"{event['zero_ms']:.1f} ms",
                    f"First zero after the test driver requested a stop. Rest at {event['rest_ms']:.1f} ms.",
                    "",
                ),
                (
                    "Monitor killed",
                    f"{monitor['zero_ms']:.1f} ms",
                    f"First zero from the server interlock. Rest at {monitor['rest_ms']:.1f} ms.",
                    "",
                ),
                (
                    "Scope",
                    "One each",
                    "Individual rover recordings. No human reaction or physical braking measurement.",
                    "",
                ),
            ],
        ),
        "limits": boxes(
            "Where the evidence ends",
            [
                (
                    "Invisible obstacles",
                    "2 misses",
                    "The camera saw no obstruction when rendering hid the obstacle.",
                    "warning",
                ),
                (
                    "Simulator geometry",
                    "2 blocks",
                    "A second check read collision shapes and refused both starts.",
                    "",
                ),
                (
                    "Transfer to hardware",
                    "Open",
                    "A physical robot would need separately validated sensing and stopping tests.",
                    "warning",
                ),
            ],
        ),
        "verify": """<p class="over">Reproduce the evidence</p><h2>Inspect the decisions and replay the failures.</h2>
       <code>python3 scripts/replay.py</code><p>Open reports/v12/review.html to explore each trial.<br>HERMES · Mars rover safety study · Gazebo Harmonic</p>""",
    }, pixels


def main():
    from playwright.sync_api import sync_playwright
    import imageio_ffmpeg

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.output.exists() or OUTPUT.read_text() != render():
        raise SystemExit("Use a fresh output path and rebuild the evidence viewer first")
    if args.preview:
        args.output.mkdir()
    assert sum(s for s, _, _ in SCENES) == 90
    body, pixels = slides(json.loads(AUDIT.read_text()))
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.context.set_offline(True)
        page.goto(OUTPUT.as_uri())
        page.add_style_tag(content=CSS)
        page.evaluate(
            """pixels=>{
        data.images.still=pixels;
        document.body.insertAdjacentHTML('beforeend','<div id="mast"><b>HERMES / 12</b><span id="chapter"></span><span>GAZEBO SIMULATION</span></div><div id="bodyfilm"></div><div id="caption"></div><div id="rule"></div>');
        }""",
            pixels,
        )
        index = 0
        for i, (seconds, name, caption) in enumerate(SCENES):
            moving = name not in body
            page.evaluate(
                """([i,name,html,caption,progress])=>{
              text('chapter','0'+(i+1)+' / 09');text('caption',caption);get('rule').style.width=progress+'%';
              document.body.className=html?'':'playback';get('bodyfilm').innerHTML=html;
              if(name==='sensing'){raster('still');get('still').getContext('2d').drawImage(get('depth'),0,0)}
              if(!html){
                get('robot').value=name==='vacuum'?'vacuum':'rover'; selectRobot();
                get('distance').value=name==='failure'?'1':'1.02';change();
                text('verdict', (name==='vacuum'?'Vacuum':'Rover')+' · '+get('verdict').textContent);
                text('meaning','Requested gap '+active.requested.toFixed(3)+' m · elapsed simulation time in ms');
                text('cameraNote','Recorded depth, slowed playback. Orange is near. Time begins at first measured obstacle gap.');
              }
            }""",
                [i, name, body.get(name, ""), caption, 100 * (index / FPS + seconds) / 90],
            )
            page.evaluate("async()=>Promise.all(Array.from(document.images,im=>im.decode()))")
            element = "#instrument .grid" if moving else "#bodyfilm"
            rect = page.locator(element).bounding_box()
            if rect["y"] + rect["height"] > 748 or page.evaluate("get('bodyfilm').scrollHeight>670"):
                raise ValueError((name, rect))
            for j in range(1 if args.preview else seconds * FPS):
                if moving:
                    page.evaluate(
                        "v=>draw(duration*v)", 0.6 if args.preview else min(1, j / (FPS * (seconds - 2)))
                    )
                target = Path(temp) / f"{index:04d}.png"
                if args.preview:
                    page.screenshot(path=args.output / (name + ".png"))
                elif j == 0 or moving:
                    page.screenshot(path=target)
                    first = target
                else:
                    target.hardlink_to(first)
                index += 1
        browser.close()
        if not args.preview:
            subprocess.run(
                [
                    imageio_ffmpeg.get_ffmpeg_exe(),
                    "-loglevel",
                    "error",
                    "-n",
                    "-framerate",
                    str(FPS),
                    "-i",
                    str(Path(temp) / "%04d.png"),
                    "-c:v",
                    "libx264",
                    "-threads",
                    "2",
                    "-pix_fmt",
                    "yuv420p",
                    "-crf",
                    "17",
                    "-movflags",
                    "+faststart",
                    "-an",
                    str(args.output),
                ],
                check=True,
            )


if __name__ == "__main__":
    main()
