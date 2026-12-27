"""Validate each caption and match the decoded voice to the original Bella recording."""

import argparse
from array import array
import hashlib
from math import sqrt
from pathlib import Path
import subprocess

import imageio_ffmpeg

from film_v14 import EDIT, FOLDER, FPS, LEAD, cues, subtitles

RATE = 8000


def decode(path):
    return array(
        "h",
        subprocess.check_output(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-v",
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
                str(RATE),
                "-",
            ]
        ),
    )


def verify(video, original, edit):
    if hashlib.sha256(original.read_bytes()).hexdigest() != edit["hash"]:
        raise ValueError("Unexpected narration")
    frames, duration = imageio_ffmpeg.count_frames_and_secs(str(video))
    if frames != FPS * 90 or abs(duration - 90) > 0.04:
        raise ValueError("Unexpected film duration")
    if video.with_suffix(".vtt").read_text() != subtitles(edit):
        raise ValueError("Subtitle track differs from edit")
    audio, source = decode(video), decode(original)
    if abs(len(audio) / RATE - 90) > 0.05:
        raise ValueError("Audio length mismatch")
    end = 0
    for start, stop, line in cues(edit):
        if not (end <= start < stop <= 90 and line):
            raise ValueError("Overlapping captions")
        clip = audio[round(start * RATE) : round(stop * RATE)]
        if sum(v * v for v in clip) / len(clip) < 100**2:
            raise ValueError(f"No narration under {line}")
        end = stop
    scores = []
    for chapter, (a, b) in enumerate(zip(edit["cut"], edit["cut"][1:])):
        part = source[round(a * RATE) : round(b * RATE)]
        offset = round((edit["start"][chapter] + LEAD) * RATE)
        sample = audio[offset : offset + len(part)]
        norm = sqrt(sum(i * i for i in part) * sum(i * i for i in sample))
        corr = sum(x * y for x, y in zip(part, sample, strict=True)) / norm
        if corr < 0.95:
            raise ValueError(
                f"Chapter {chapter + 1} voice or timing mismatch ({corr:.4f})"
            )
        scores.append(corr)
    print(
        f"{duration:.2f} s, {frames} frames, {len(list(cues(edit)))} captions, "
        f"{len(scores)} matching voice sections, minimum correlation {min(scores):.4f}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", nargs="?", type=Path, default=FOLDER / "demo.mp4")
    parser.add_argument(
        "--alternate", type=Path, help="Original Bella A MP3 for the alternate cut"
    )
    args = parser.parse_args()
    verify(
        args.video,
        args.alternate or FOLDER / "narration.mp3",
        EDIT["A" if args.alternate else "B"],
    )
