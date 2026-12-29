"""Build a 90-second local briefing. No network or speech service is needed."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from build_v13 import cameras
from replay_v14 import FOLDER, load, digest

FPS = 20
LEAD = 0.42
EDIT = json.loads(Path(__file__).with_suffix(".json").read_text())


def cues(edit):
    for i, group in enumerate(edit["lines"]):
        offset = edit["start"][i] + LEAD - edit["cut"][i]
        for j, (t, line) in enumerate(group):
            end = group[j + 1][0] if j + 1 < len(group) else edit["cut"][i + 1]
            yield round(offset + t, 3), round(offset + end, 3), line


def subtitles(edit):
    def clock(t):
        return f"00:{int(t // 60):02}:{t % 60:06.3f}"

    return (
        "WEBVTT\n\n"
        + "\n\n".join(f"{clock(a)} --> {clock(b)}\n{line}" for a, b, line in cues(edit))
        + "\n"
    )


def materials():
    data = json.loads((FOLDER / "audit.json").read_text())
    rows = {
        r["name"]: r
        for r in data["attempts"]
        if r["complete"] and ("braking" not in r or r["braking"]["boundary"])
    }
    archive = FOLDER.parent / "v13"
    shot = next(
        r
        for r in json.loads((archive / "audit.json").read_text())
        if r["complete"] and r["name"] == "film0"
    )
    path = archive / "trials" / shot["file"]
    if digest(path) != shot["sha256"]:
        raise ValueError("Archived camera mismatch")
    frames = cameras(load(path))
    comparisons = {}
    for profile in ("rover", "vacuum"):
        for kind in ("low_shifted", "both_missing"):
            for version in (13, 14):
                name = f"pair_{profile}_{kind}_{version}"
                row = rows[name]
                raw = FOLDER / "trials" / row["file"]
                if digest(raw) != row["sha256"]:
                    raise ValueError(name)
                d = load(raw)
                c = d["cases"][1]
                samples = [r for r in d["samples"] if c["begin"] <= r["at"] <= c["end"]]
                item = row["items"][1]
                curve = [
                    (
                        round((r["sim"] - samples[0]["sim"]) * 1000),
                        1000 * (r["x"] - samples[0]["x"]),
                    )
                    for r in samples
                ]
                if abs(max(v for _, v in curve) - item["forward_mm"]) > 0.0001:
                    raise ValueError("Unexpected motion")
                event = next(
                    e
                    for e in d["events"]
                    if e["request_id"] == c["request"] and e["event"] == "decision"
                )
                scan = event["drive"].get("curtain")
                comparisons[name] = dict(
                    item, curve=curve, rays=scan["ranges"] if scan else []
                )
        tag = rows[f"tag_{profile}_both_missing"]["items"][1]
        comparisons[profile + "_tag"] = tag
    brake = [rows[f"bench_rover_25_{v}"]["braking"] for v in range(25, 151, 25)]
    motion = [
        dict(profile=r["profile"], speed=r["speed"], gap=r["gap"], **r["intrusion"])
        for r in rows.values()
        if r["name"].startswith("motion_")
    ]
    if (
        len(motion) != 16
        or sum(r["min_m"] < 1 for r in motion) != 4
        or data["summary"]["untagged_blocked"] != 8
        or data["summary"]["tagged_blocked"] != 2
    ):
        raise ValueError("Review the script against the new study")
    return dict(
        photos=[f["external"] for f in frames],
        pairs=comparisons,
        motion=motion,
        brake=brake,
        summary=data["summary"],
    )


def audio_filter(edit):
    pieces = []
    for i, (a, b) in enumerate(zip(edit["cut"], edit["cut"][1:])):
        delay = round((edit["start"][i] + LEAD) * 1000)
        pieces.append(
            f"[1:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS,adelay={delay}:all=1[a{i}]"
        )
    pieces.append(
        "".join(f"[a{i}]" for i in range(len(pieces)))
        + f"amix=inputs={len(pieces)}:normalize=0,apad=whole_dur=90[voice]"
    )
    return ";".join(pieces)


def render(out, original, edit, preview, *, scenes=None, canvas=None, threads=4):
    import imageio_ffmpeg
    from playwright.sync_api import sync_playwright

    if hashlib.sha256(original.read_bytes()).hexdigest() != edit["hash"]:
        raise ValueError("Mismatched Bella recording")
    data = materials() if scenes is None else scenes()
    data.update(start=edit["start"], cues=list(cues(edit)))
    with sync_playwright() as pw, TemporaryDirectory() as tmp:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        page.context.set_offline(True)
        page.set_content('<canvas width="1600" height="900"></canvas>')
        page.evaluate((canvas or Path(__file__).with_suffix(".js")).read_text(), data)
        if preview:
            out.mkdir(parents=True, exist_ok=True)
            for i, (a, b) in enumerate(zip(edit["start"], edit["start"][1:])):
                frame = page.evaluate("t=>draw(t)", a + (b - a) * 0.82)
                (out / f"{i}.jpg").write_bytes(base64.b64decode(frame))
            for a, b, _ in cues(edit):
                page.evaluate("t=>draw(t)", (a + b) / 2)
        else:
            if out.exists() or out.with_suffix(".vtt").exists():
                raise FileExistsError("Use a fresh output filename")
            video = Path(tmp) / "movie.mp4"
            cmd = [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-loglevel",
                "error",
                "-f",
                "image2pipe",
                "-framerate",
                str(FPS),
                "-vcodec",
                "mjpeg",
                "-i",
                "-",
                "-i",
                str(original),
                "-filter_complex",
                audio_filter(edit),
                "-map",
                "0:v",
                "-map",
                "[voice]",
                "-c:v",
                "libx264",
                "-threads",
                str(threads),
                "-preset",
                "veryfast",
                "-crf",
                "16",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-ar",
                "48000",
                "-t",
                "90",
                "-movflags",
                "+faststart",
                "-map_metadata",
                "-1",
                str(video),
            ]
            with subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
                for i in range(90 * FPS):
                    ff.stdin.write(
                        base64.b64decode(page.evaluate("t=>draw(t)", i / FPS))
                    )
                    if i % (10 * FPS) == 0:
                        print(i // FPS, "seconds", flush=True)
                ff.stdin.close()
                if ff.wait():
                    raise RuntimeError("Encoder failed")
            with out.open("xb") as dest:
                dest.write(video.read_bytes())
            out.with_suffix(".vtt").write_text(subtitles(edit))
        browser.close()


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--preview", action="store_true")
    cli.add_argument("--alternate", type=Path, help="Optional original Bella A MP3")
    args = cli.parse_args()
    render(
        args.output,
        args.alternate or FOLDER / "narration.mp3",
        EDIT["A" if args.alternate else "B"],
        args.preview,
    )
