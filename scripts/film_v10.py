"""Render a 90-second silent, captioned walkthrough of the v10 recorded evidence."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from playwright.sync_api import sync_playwright
from build_site_v10 import OUTPUT, ROOT, render
from scripts.replay import read

# Start with the recorded worst v8 wait for zero. Reveal real samples at 1/8 speed.
SCENES = [
    (7, "intro", "A rover is moving when its motion monitor dies. What keeps the last command from driving it forward?"),
    (8, "mechanism", "In v8, each renewal could send another forward command. In v10, the drive receives one start per movement."),
    (10, "trial", "Seed 1010 at one-eighth speed. The triangle marks a late forward command. White lines mark the first zeros."),
    (8, "summary", "All 100 matched controls moved and stopped. After monitor loss, the v10 drive observer saw no late forward commands."),
    (7, "limits", "An earlier zero did not always mean an earlier stop. In eight pairs the wheels took longer to reach rest."),
    (8, "hidden", "Seed 852. A hidden surface is inside the one-metre boundary. The extra sensor sees its model origin and vetoes motion."),
    (7, "clear", "Move the fixture away and the same forward request passes. The drive receives one start followed by zeros."),
    (8, "offset", "Keep the surface close but shift its origin. Both trials fooled the gate. This one delivered an unsafe start."),
    (8, "intrusion", "A hidden obstacle enters during motion. Each monitor sends another renewal. Neither becomes a new drive command."),
    (10, "handoff", "In the v9 operator study, acknowledging an alert kept the stop locked. Only rearm and a new request allowed motion."),
    (9, "verify", "Replay the saved logs, including the unsafe approvals. These tests cannot establish physical braking or human reaction times."),
]

STYLE = """
body{font-size:26px;overflow:hidden}
main{width:1400px;height:645px;display:flex;align-items:center;margin-top:12px}
header{height:80px;width:1400px;font-size:20px}
header nav,footer,section,#intro .buttons,#trial>p:not(.kicker),#trial>.row,
#verify .buttons,#verify .note,#scenario #log,#handoff a{display:none!important}
main section.on{display:block!important;width:100%;border:0;padding:0}
main section.on.split,main #intro.on{display:grid!important}
h1{font-size:80px}h2{font-size:60px}h3{font:normal 60px/1.1 Georgia,serif}
#intro img{aspect-ratio:1.5;object-fit:cover}
.kicker,.signature,small{font-size:22px}
.note,figcaption{font-size:22px}
.stats{margin:48px 0}.stats b{font-size:65px}.stats em{font-size:23px}
#scenario button{font-size:22px}
#scenario figure{padding:22px 30px}#scenario dl{font-size:24px}
#verdict{font-size:30px}#diagram{height:198px}
#trial h2{font-size:46px;margin-bottom:22px}
#trial .kicker{margin-bottom:4px}#graph{padding:22px 36px}
#graph .row span,#graph .row{font-size:23px}#graph .key{font-size:20px}
#graph svg{height:153px}#graph svg text{font-size:17px}
code{font-size:40px;padding:22px 30px}
#caption{position:fixed;bottom:0;left:0;right:0;height:150px;background:#14242b;color:white;
display:flex;align-items:center;font-size:32px;padding:10px 100px;line-height:1.38}
#progress{position:fixed;bottom:150px;left:0;height:6px;background:#b94d23}
#slide .split{margin-top:45px}#slide h3{font-size:42px;margin-bottom:16px}
#slide .split>div{border-left:3px solid #006456;padding:8px 24px;align-self:start}
#slide b{color:#006456;font-size:50px}#slide .note{margin-top:35px}
"""


def slides():
    audit = read(ROOT/"reports/v10/audit.json")
    first, second = [c for run in audit["perception"] for c in run["cases"] if c["name"] == "intrusion"]
    return {
        "mechanism": ("Monitor loss / Safety boundary", "A renewal should never restart the drive.",
                      [("01 / Start", "A current sensor check and an authorized request permit one forward command."),
                       ("02 / Stop", "A process exit or an expired 150 ms lease trips the server. It repeatedly sends zero.")],
                      "Test trigger · The driver requests monitor termination after observed wheel speed exceeds 0.05 m/s."),
        "limits": ("Availability / 114 attempts", "What the median leaves out",
                   [("14 incomplete attempts", "The planned crash never happened. Some requests finished at the bridge without a start reaching the observer."),
                    ("8 slower stops", "Wheel rest came later in eight pairs. Travel increased in five. The first zero arrived sooner in all 100.")],
                   "Seed 1094 · One upstream renewal receipt was missing. The downstream trace is retained."),
        "intrusion": ("Two moving trials / Hidden surface", "A zero command comes before wheel rest.",
                      [(f"Seed {s}", f"First zero at <b>{r['zero_ms']:.1f} ms</b><br>Wheel rest at <b>{r['rest_ms']:.1f} ms</b>")
                       for s, r in ((851, first), (852, second))],
                      "Measured from the placement request on the host clock. The exact instant of the scene change is unknown.")
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or OUTPUT.read_text() != render():
        raise SystemExit("Use an up-to-date site and a fresh output path")
    assert sum(s for s, _, _ in SCENES) == 90
    fps = 10
    cards = slides()
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.context.set_offline(True)
        page.goto(OUTPUT.as_uri())
        page.add_style_tag(content=STYLE)
        page.evaluate("""()=>{
          document.querySelector('main').insertAdjacentHTML('beforeend','<section id="slide"></section>');
          document.querySelector('header').insertAdjacentHTML('beforeend','<small>Gazebo simulation / Recorded evidence</small>');
          document.body.insertAdjacentHTML('beforeend','<div id="caption"></div><div id="progress"></div>');
          el("trial").querySelector(".kicker").textContent="Seed 1010 / Wheel speed at ⅛ speed";
          document.querySelector("#graph .key").textContent="Recorded odometry in m/s · Time from the kill request in milliseconds";
        }""")
        frame = 0
        for seconds, name, caption in SCENES:
            page.evaluate("""([name,caption,card,progress])=>{
              document.querySelectorAll("section").forEach(s=>s.classList.remove("on"));
              if(card){
                const [tag,title,cols,note]=card;
                el("slide").innerHTML='<p class="kicker">'+tag+'</p><h2>'+title+'</h2><div class="split">'+
                    cols.map(([h,p])=>'<div><h3>'+h+'</h3><p>'+p+'</p></div>').join("")+
                    '</div><p class="note">'+note+'</p>';
                name="slide";
              }
              if(["hidden","clear","offset"].includes(name)){showCase(name);name="scenario"}
              el(name).classList.add("on");
              el("caption").textContent=caption;
              el("progress").style.width=progress+"%";
              window.scrollTo(0,0);
            }""", [name, caption, cards.get(name), 100*(frame/fps+seconds)/90])
            for i in range(seconds*fps):
                if name == "trial":
                    page.evaluate("t=>{scrub.value=t;draw()}", min(1200, 12.5*i))
                if not i:
                    box = page.locator("section.on").bounding_box()
                    if not box or box["y"] < 79 or box["y"]+box["height"] > 743:
                        raise ValueError(f"Check {name}: {box}")
                target = Path(tmp)/f"{frame:04}.png"
                if not i or name == "trial":
                    page.screenshot(path=target)
                    source = target
                else:
                    target.hardlink_to(source)
                frame += 1
        browser.close()
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-n", "-framerate", str(fps),
                        "-i", str(Path(tmp)/"%04d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "17", "-threads", "3", "-movflags", "+faststart", "-an", str(args.output)], check=True)


if __name__ == "__main__":
    main()
