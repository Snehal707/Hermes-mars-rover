"""90 s silent annotated screen replay. No synthesized rover or physical footage."""
import argparse
from base64 import b64encode
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from playwright.sync_api import sync_playwright
from build_v9 import OUTPUT, ROOT, render

# Seconds, tab, recorded frame or (scenario, event), caption.
SCENES = [
    (6, -1, 0, "Imagine a delivery robot stopped in a hallway. The person walks away. The operator is busy."),
    (5, 1, (0, "obstacle"), "Seed 1904 · The first request fails before motion. The mast sees an obstacle inside the one-metre boundary."),
    (5, 1, (0, "clear_but_locked"), "The path clears. The drive request fails again. Clearing an obstacle cannot release a stop."),
    (5, 1, (0, "ack_only"), "After 10.515 seconds the script acknowledges the incident. A new drive request still fails."),
    (4, 1, (0, "rearmed"), "Only a separate authorized rearm restores readiness. Nothing moves yet."),
    (4, 1, (0, "forward"), "A fresh request reaches the drive. This time the wheels move."),
    (4, 1, (0, "rest"), "A zero command follows. The last wheel sample confirms rest in simulation."),
    (6, 1, (1, "unattended"), "Seed 1902 · No operator returns. The rover refuses another request after more than 16 seconds."),
    (6, 1, (2, "rearm_denied"), "Seed 1905 · The operator returns too late. The 15-second acknowledgement has expired. Rearm fails."),
    (6, 6, 1, "A separate browser trial shows the acknowledged lock. Sound is optional. The test measured no human response."),
    (5, 6, 3, "After rearm and a completed test pulse, emergency stop locks the controls again."),
    (11, 2, 0, "Earlier v7 pair · The monitor dies mid-drive. Watch the stock wheels keep turning while the watchdog stops the other rover."),
    (7, 3, 0, "In v8 all 100 controls moved and all 100 monitor losses ended at rest. Twelve runs still received a late forward command."),
    (8, 4, 0, "The limit · A second copy catches a substituted reading. Both source-blind trials still permitted unsafe motion."),
    (8, -2, 0, "Run the replay to check the successes and failures. These recordings cannot establish physical braking or human response time."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or OUTPUT.read_text() != render():
        raise SystemExit("Use a fresh output and an up-to-date review")
    assert sum(scene[0] for scene in SCENES) == 90
    fps = 10
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        p = browser.new_page(viewport=dict(width=1600, height=1000))
        p.context.set_offline(True)
        p.goto(OUTPUT.as_uri())
        p.evaluate('document.body.className="film"')
        p.add_style_tag(content="""
          .film section:nth-of-type(3) label{display:none}
          .film #caption{font-size:26px;min-height:123px}
          .film #delays .lead{font-size:23px}
          .film .event{min-height:355px}
          .film .event h2{font-size:38px}
          .film button{pointer-events:none}
          .film .handoff article{font-size:21px}
          .film .intro h1{max-width:18ch}
          .film .lead{font-size:22px;max-width:1250px}
          .film main{padding-top:30px}
          .film .handoff img{max-height:585px}
          .film .scroll{max-height:232px}
          .film .intro{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:54px;padding-top:76px}
          .film .intro h1{font-size:70px}
          .film .intro p,.film .handoff p{font-size:23px}
          .film .intro small{display:block;margin-top:14px;font-size:18px}
          .film .intro code{font-size:24px;font-weight:600;color:#115974}
          .film .intro img{max-height:515px;object-fit:contain}
        """)
        frames = 0
        for seconds, tab, index, text in SCENES:
            p.evaluate('text=>document.getElementById("caption").textContent=text', text)
            if tab < 0:
                image = "reports/v5/exterior.png" if tab == -1 else "reports/v9/browser/operator.png"
                photo = b64encode((ROOT/image).read_bytes()).decode("ascii")
                title, desc, source = (
                    ("Who can restart a stopped robot?", "HERMES Mars Rover · Drawerrr AI Mobility Safety Challenge",
                     "Archived Gazebo view · v5") if tab == -1 else
                    ("14 worlds. 44 refusals. 12 safe restarts.", "From the extracted repository, run", "v9 dashboard · Two unattended runs stayed locked · One incomplete attempt excluded"))
                p.evaluate("""([title,desc,photo,source,end])=>{
                    document.querySelector('main').hidden=true;
                    const box=document.createElement("main");box.id="intro";
                    box.innerHTML='<div class="intro"><div><h1>'+title+'</h1><p>'+desc+'</p>'+
                     (end?'<code>python3 scripts/replay.py</code>':'<strong>Gazebo simulation · Recorded evidence</strong>')+
                     '</div><div><img src="data:image/png;base64,'+photo+'"><small>'+source+'</small></div></div>';
                    document.body.append(box);return box.querySelector("img").decode()
                }""", [title, desc, photo, source, tab == -2])
            else:
                p.evaluate("""([tab, index])=>{
                    document.getElementById("intro")?.remove();
                    document.querySelector("main").hidden=false;
                    document.querySelectorAll("nav button")[tab].click();
                    if(tab===1) {
                      document.querySelectorAll("#modes button")[index[0]].click();
                      const eventIndex=run.stages.findIndex(e=>e.key===index[1]);
                      if(eventIndex<0)throw Error("Missing recorded event");
                      showStep(eventIndex);
                    }
                    if(tab===6) {
                      document.querySelectorAll("#steps button")[index].click();
                      return document.getElementById("frame").decode();
                    }
                }""", [tab, index])
            for i in range(seconds*fps):
                if tab == 2:
                    p.evaluate('n=>{document.getElementById("time").value=n;draw()}', min(2000, 25*i))
                if i == 0:
                    bottom = p.evaluate("""() => [...document.querySelectorAll("main:not([hidden]) section:not([hidden]),#intro .intro")]
                                          .map(e=>e.getBoundingClientRect().bottom)""")
                    if max(bottom) > 877:
                        raise RuntimeError(f"Caption overlap on tab {tab}: {bottom}")
                path = Path(tmp)/f"{frames:04d}.png"
                if tab == 2 or i == 0:
                    p.screenshot(path=path)
                    source_frame = path
                else:
                    path.hardlink_to(source_frame)
                frames += 1
        browser.close()
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-n", "-framerate", str(fps),
                        "-i", str(Path(tmp)/"%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "17", "-threads", "3", "-movflags", "+faststart", "-an", str(args.output)], check=True)


if __name__ == "__main__":
    main()
