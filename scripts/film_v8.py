"""90 s silent annotated screen replay. No synthesized rover or physical footage."""
import argparse
from base64 import b64encode
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from playwright.sync_api import sync_playwright
from build_v8 import OUTPUT, ROOT, render

# Seconds, viewer tab, operator frame, caption.
SCENES = [
    (8, -1, 0, "A rover requests forward motion. If a target is within one metre, even the first nonzero command is a failure."),
    (10, 2, 0, "Seed 851 · The separate subscriber exposes a false clear. Hide the target at the source and the same check fails."),
    (8, 3, 0, "The raised camera passed all ten near controls. All three mounts still blocked the five closer targets."),
    (12, 0, 0, "Two seconds slowed down · In this pair the watchdog sends zero at 103 ms. Wheel rest comes later at 611 ms."),
    (10, 1, 0, "100 new worlds · All clear controls moved and stopped. In 12 runs, a forward command arrived after the kill request."),
    (8, 4, 0, "A separate live browser test starts with motion locked. The camera preview is for the operator."),
    (8, 4, 1, "Acknowledging an incident keeps the drive locked. Recovery requires a second authorized action."),
    (8, 4, 2, "Rearm permits a fresh request. The forward preset requests 0.04 metres per second for 40 milliseconds."),
    (8, 4, 3, "The emergency stop follows the completed pulse. The operator must recover again before requesting motion."),
    (10, -2, 0, "Replay the recorded evidence locally. The two unsafe source-blind approvals remain visible in the results."),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or OUTPUT.read_text() != render():
        raise SystemExit("Use a fresh output and an up-to-date review")
    fps = 10
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        p = browser.new_page(viewport=dict(width=1600, height=1000))
        p.context.set_offline(True)
        p.goto(OUTPUT.as_uri())
        p.evaluate('document.body.className="film"')
        p.add_style_tag(content="""
          .film section:first-of-type label{display:none}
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
                image = "reports/v5/exterior.png" if tab == -1 else "reports/v7/compare.png"
                photo = b64encode((ROOT/image).read_bytes()).decode("ascii")
                title, desc, source = (
                    ("Can a rover refuse a false clear?", "HERMES Mars Rover · Drawerrr AI Mobility Safety Challenge",
                     "Archived Gazebo view · v5") if tab == -1 else
                    ("Check every result.", "From the extracted repository, run", "Archived v6 and v7 command comparison"))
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
                    if(tab===4) {
                      document.querySelectorAll("#steps button")[index].click();
                      return document.getElementById("frame").decode();
                    }
                }""", [tab, index])
            for i in range(seconds*fps):
                if tab == 0:
                    p.evaluate('n=>{document.getElementById("time").value=n;draw()}', min(2000, 20*i))
                path = Path(tmp)/f"{frames:04d}.png"
                if tab == 0 or i == 0:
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
