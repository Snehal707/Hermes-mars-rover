"""Render the 90-second v13 briefing from recorded cameras, audit and local Bella take."""

import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_v13 import FOLDER, OUTPUT, cameras, load

# Scene boundary in video seconds, then the corresponding silence in source seconds.
# Keep speech at 1x. The final shot leaves time to read the replay command.
START = [0, 9, 21, 34, 46, 55, 66, 74, 80, 90]
CUT = [0, 7.06, 17.10, 28.14, 38.46, 45.49, 54.47, 60.90, 65.5, 74]
LINES = [
    [
        (0, "A Mars rover is already moving."),
        (2.4, "An obstacle enters its path."),
        (4.6, "Can the rover stop with a metre to spare?"),
    ],
    [
        (7.39, "This is HERMES, running in Gazebo under Mars gravity."),
        (11.51, "The AI proposes a drive."),
        (13.68, "A separate supervisor decides whether the wheels may turn."),
    ],
    [
        (17.46, "Watch the same hidden hazard in two earlier experiments."),
        (21.42, "The first system allowed motion."),
        (
            23.59,
            "The next blocked it, then allowed a fresh request once the path was clear.",
        ),
    ],
    [
        (28.45, "Now watch the crossing."),
        (30.18, "On the right, colour shows distance."),
        (
            32.8,
            "The range model also looks sideways, estimating whether a surface will enter the driving corridor.",
        ),
    ],
    [
        (38.73, "It shares simulator geometry with the final guard."),
        (42.01, "If that geometry is wrong, both can miss the hazard."),
    ],
    [
        (45.8, "What if the monitor crashes?"),
        (47.95, "We kill it during motion, then measure the time to zero"),
        (50.9, "and the time until every wheel and the chassis stop."),
    ],
    [
        (54.73, "The drive stays locked while the operator is away."),
        (57.82, "Acknowledging the alert alone cannot restart it."),
    ],
    [
        (61.20, "We also test a vacuum under Earth gravity."),
        (64.02, "Its results are separate."),
    ],
    [
        (
            65.75,
            "An obstacle appearing inside one metre can still breach the boundary.",
        ),
        (70.17, "Open the logs and replay the evidence, including the failures."),
    ],
]
FPS = 10
LEAD = 0.45


def subtitle_time(s):
    return f"00:{int(s // 60):02}:{s % 60:06.3f}"


def cues():
    for i, chapter in enumerate(LINES):
        for k, (t, line) in enumerate(chapter):
            end = chapter[k + 1][0] if k + 1 < len(chapter) else CUT[i + 1]
            yield START[i] + LEAD + t - CUT[i], START[i] + LEAD + end - CUT[i], line


def subtitles():
    return (
        "WEBVTT\n\n"
        + "\n\n".join(
            f"{subtitle_time(t)} --> {subtitle_time(end)}\n{s}" for t, end, s in cues()
        )
        + "\n"
    )


def mux(exe, folder, output):
    tracks = []
    for i in range(9):
        delay = round(1000 * (START[i] + LEAD))
        tracks.append(
            f"[1:a]atrim=start={CUT[i]}:end={CUT[i + 1]},asetpts=PTS-STARTPTS,adelay={delay}:all=1[a{i}]"
        )
    tracks.append(
        "".join(f"[a{i}]" for i in range(9))
        + "amix=inputs=9:normalize=0,alimiter=limit=0.94:level=0,apad=whole_dur=90[a]"
    )
    subprocess.run(
        [
            exe,
            "-loglevel",
            "error",
            "-n",
            "-framerate",
            str(FPS),
            "-i",
            str(folder / "%04d.png"),
            "-i",
            str(FOLDER / "narration.mp3"),
            "-filter_complex",
            ";".join(tracks),
            "-map",
            "0:v",
            "-map",
            "[a]",
            "-t",
            "90",
            "-threads",
            "2",
            "-c:v",
            "libx264",
            "-crf",
            "17",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            str(output),
        ],
        check=True,
    )


def render_video(view, output, preview):
    from playwright.sync_api import sync_playwright
    import imageio_ffmpeg

    if preview:
        preview.mkdir(exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        folder = Path(tmp)
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.context.set_offline(True)
        page.goto(view.as_uri())
        # Use every available exterior image for the opening, including the
        # measured stop after the last synchronized three-camera frame.
        log = page.evaluate("rowFor('film1').file")
        opening = cameras(load(FOLDER / "trials" / log), exterior_only=True)
        start = next(
            i
            for i, f in enumerate(opening)
            if f["phase"] == "running" and f["speed"] > 0
        )
        opening = opening[start:]
        if opening[-1]["phase"] != "rest" or not any(
            f["phase"] == "braking" for f in opening
        ):
            raise ValueError("opening needs recorded motion, braking and rest")
        page.evaluate("frames=>{window.opening=frames}", opening)
        page.evaluate(Path(__file__).with_name("film_v13.js").read_text())
        for i in range(9):
            duration = START[i + 1] - START[i]
            page.evaluate("i=>scene(i)", i)
            prior = None
            for j in [duration * FPS // 2] if preview else range(duration * FPS):
                t = START[i] + j / FPS
                line = next((s for a, b, s in cues() if a <= t < b), "")
                key = page.evaluate(
                    "args=>advance(...args)", [i, j / FPS / duration, line]
                )
                file = folder / f"{round(t * FPS):04}.png"
                if key == prior:
                    file.hardlink_to(first)
                else:
                    prior = key
                    first = file
                    page.screenshot(path=preview / f"s{i}.png" if preview else file)
            print("Rendered chapter", i + 1, flush=True)
        browser.close()
        if not preview:
            mux(imageio_ffmpeg.get_ffmpeg_exe(), folder, output)
            (FOLDER / "demo.vtt").write_text(subtitles())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--view", type=Path, default=OUTPUT)
    parser.add_argument("--preview", type=Path)
    parser.add_argument("--output", type=Path, default=FOLDER / "demo.mp4")
    args = parser.parse_args()
    render_video(args.view.resolve(), args.output, args.preview)
