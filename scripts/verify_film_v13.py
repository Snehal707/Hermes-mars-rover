"""Decode the briefing to verify frame count, captions and a non-silent voice in each chapter."""

from array import array
import math
from pathlib import Path
import subprocess
import sys

import imageio_ffmpeg
from film_v13 import FPS, START, cues, subtitles, FOLDER


def verify_film(path):
    count, duration = imageio_ffmpeg.count_frames_and_secs(str(path))
    if count != 90 * FPS or abs(duration - 90) > 0.04:
        raise ValueError(f"unexpected duration {duration} or frame count {count}")
    if (path.parent / "demo.vtt").read_text() != subtitles():
        raise ValueError("caption file changed")
    previous = 0
    for start, end, line in cues():
        if not (previous <= start < end <= duration and line):
            raise ValueError("overlap or uncaptioned chapter")
        previous = end
    rate = 16000
    raw = subprocess.check_output(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-loglevel",
            "error",
            "-xerror",
            "-i",
            str(path),
            "-map",
            "0:a:0",
            "-f",
            "s16le",
            "-ac",
            "1",
            "-ar",
            str(rate),
            "-",
        ]
    )
    samples = array("h", raw)
    if sys.byteorder == "big":
        samples.byteswap()
    if abs(len(samples) / rate - 90) > 0.1:
        raise ValueError("unexpected audio duration")
    for start, end in zip(START, START[1:]):
        fragment = samples[rate * start : rate * end]
        if math.sqrt(sum(n * n for n in fragment) / len(fragment)) < 50:
            raise ValueError(f"silent chapter at {start}")
    print(
        f"{count} frames, {duration} s, {len(list(cues()))} cues, audible signal in all {len(START) - 1} chapters"
    )


if __name__ == "__main__":
    verify_film(Path(sys.argv[1]) if len(sys.argv) > 1 else FOLDER / "demo.mp4")
