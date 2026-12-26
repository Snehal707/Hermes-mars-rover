"""Silent walkthrough of actual recorded decisions. The replay is independent of the film."""
import argparse
from base64 import b64encode
import hashlib
from pathlib import Path
import subprocess
import tempfile
import imageio_ffmpeg
from playwright.sync_api import sync_playwright
from build_v7 import ROOT, OUTPUT, render

STYLE = """
body{background:#f1f4f7}
nav,.metrics,footer{display:none}
.wrap,main{padding-inline:68px;max-width:none}
body>header{background:#121e2c}
#caption{color:white;background:#192c40;padding:22px 68px;border-bottom:4px solid #e17746}
#caption b{font-size:33px;line-height:1.25;letter-spacing:-.02em}
#caption p{color:#dce7f4;font-size:22px;margin-top:6px}
article code{font-size:23px}
article h2{font-size:31px}
article p,section small,dt,dd,#explain,figcaption{font-size:19px}
.top{margin-top:16px}
.top h1{font-size:28px}
.verdicts,.columns{margin:12px 0}
section,article{padding:14px 19px}
dl div{padding:5px 0}
#cover{position:fixed;inset:0;background:#121e2c;color:white;display:grid;grid-template-columns:1.13fr 1fr;align-items:center;gap:42px;padding:80px}
#cover h1{font-size:74px;line-height:1.06}
#cover img{width:100%}
#cover p{font-size:28px;color:#dbe3ee;margin:26px 0}
#cover small{color:#ffab76;display:block;font-size:21px;margin-bottom:32px}
#cover figcaption{color:#dbe3ee;margin-top:18px}
"""
SCENES = [
    ("Compare", "The same obstacle, with four false-clear inputs.",
     "v6 published forward velocity. A separate proximity scan kept v7 at zero before the first drive command."),
    ("Clear path", "What happens when the path is clear?",
     "The subscriber received forward velocity followed by zero. This trace measures commands, not physical braking."),
    ("Intrusion", "An obstacle appears after the drive begins.",
     "The monitor checks its own scanner during motion. A later zero cannot undo movement already made."),
    ("Stall", "The controller misses its renewal.",
     "A separate process expires the motion lease. This test stalls the caller and keeps the monitor running."),
    ("Indoor cart", "The same guard in an indoor simulation.",
     "An Earth-gravity service cart faces the same four substituted channels. This is a second simulated model."),
    ("Boundary", "A conservative camera can block a safe drive.",
     "The range readings exceed the test boundary. We count this camera veto as a false stop."),
    ("Failure", "What if the separate scanner is blind too?",
     "An unsafe command gets through. The extra process still shares the simulator and its rendering assumptions.")
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or OUTPUT.read_text() != render():
        raise SystemExit("Use a fresh output and current viewer")
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
        directory = Path(directory)
        browser = pw.chromium.launch()
        page = browser.new_page(viewport=dict(width=1600,height=1000))
        page.context.set_offline(True)
        page.set_content("<style>body{font:16px/1.4 'Ubuntu Sans',system-ui,sans-serif}h1{margin:0}</style>")
        page.add_style_tag(content=STYLE)
        image = b64encode((ROOT/"reports/v5/exterior.png").read_bytes()).decode()
        page.evaluate("""image=>{
            document.body.insertAdjacentHTML('beforeend','<div id="cover"><div><small>HERMES &nbsp; / &nbsp; GAZEBO SIMULATION</small><h1>Would the rover move?</h1><p>A target is inside 1 metre. Four sensors say the path is clear.</p><p>Recorded command evidence · v7</p></div><figure><img><figcaption>Archived exterior view · v5 Gazebo world</figcaption></figure></div>');
            document.querySelector('#cover img').src='data:image/png;base64,'+image;
        }""", image)
        page.evaluate("document.querySelector('#cover img').decode()")
        page.screenshot(path=directory/"0.png")
        page.goto(OUTPUT.as_uri())
        page.add_style_tag(content=STYLE)
        page.evaluate("""()=>{
            document.querySelector("header").insertAdjacentHTML("afterend",'<div id="caption"><b></b><p></p></div>');
        }""")
        for i, (label, title, text) in enumerate(SCENES, 1):
            page.locator("nav button").filter(has_text=label).first.evaluate("button=>button.click()")
            page.evaluate("""([title,text])=>{
                document.querySelector("#caption b").textContent=title;
                document.querySelector("#caption p").textContent=text;
            }""", [title,text])
            if page.evaluate("document.querySelector('.columns').getBoundingClientRect().bottom") > 1000:
                raise RuntimeError("caption overflow in " + label)
            page.screenshot(path=directory/f"{i}.png")
        browser.close()
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel","error","-framerate","1/7","-i",
                        str(directory/"%d.png"), "-vf", "fps=25", "-c:v","libx264","-threads","3",
                        "-pix_fmt","yuv420p","-crf","15","-movflags","+faststart","-an", str(args.output)],
                       check=True)
    print(hashlib.sha256(args.output.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
