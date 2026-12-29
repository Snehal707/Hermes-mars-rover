"""Assemble the topic viewer from authentic archived pages and measured logs."""

import argparse
import gzip
import hashlib
import html
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "scripts"))
from repeat_plan_v15 import plans
from repeat_v15 import reviewed_rows
from statistics_v15 import compact
from coverage_v15 import totals
from retest_v15 import audit as changed_audit

from replay_v15 import audit
from replay_crosscheck_v15 import audit as crosscheck
from availability_v15 import analyze
from study_v15 import scenarios
from replay_array_v15 import audit as array_audit
from replay_cell_v15 import report as cell_report
from replay_probe_v15 import report as probe_report


def read(p):
    with (gzip.open if p.suffix == ".gz" else open)(p, "rt") as stream:
        return json.load(stream)


def between(s, left, right):
    return s[s.index(left) : s.index(right, s.index(left))]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_repeats(folder):
    # Check the actual files again. A progress counter alone cannot release data.
    names = {job["key"]: job for job in plans()}
    folder = folder.resolve()
    reviewed = list(reviewed_rows(folder, names, set()))
    frozen = read(ROOT / "reports/v15/repeats.json")["rows"]
    if len(reviewed) != len(frozen) or list(compact(folder, reviewed)) != frozen:
        raise ValueError(
            "Publication on hold. Original campaign differs from the audited ledger."
        )
    return frozen


def renderer_snapshot(renderer):
    # Negative results are publishable only as this exact, disclosed shortfall.
    attempts = Counter(r["name"] for r in renderer["attempts"])
    if (
        renderer["ready"]
        or renderer["counts"] != {"renderer_6": 3}
        or attempts != {"renderer_2": 9, "renderer_6": 8}
    ):
        raise ValueError("Unexpected renderer coverage")


def archives(out):
    result = []
    for line in (ROOT / "SUBMISSION.sha256").read_text().splitlines():
        key, name = line.split("  ", 1)
        if not name.startswith("reports/") or not name.endswith(
            (".json", ".json.gz", ".interrupted")
        ):
            continue
        source = ROOT / name
        if digest(source) != key:
            raise ValueError(name)
        parts = Path(name).parts
        version = int(parts[1][1:]) if re.fullmatch("v[0-9]+", parts[1]) else 1
        if version > 14:
            continue
        d = read(source) if source.stat().st_size else {"complete": False}
        if not isinstance(d, dict):
            d = {}
        category = "Archive"
        if d.get("complete") is False or d.get("passed") is False:
            category = "Incomplete / failed"
        elif "mock" in name or "ep_core" in name:
            category = "Synthetic"
        elif "audit" in name or "score" in name or "summary" in name:
            category = "Summary"
        elif "operator" in name or "handoff" in name or "browser" in name:
            category = "Operator script"
        elif d.get("complete") or d.get("passed"):
            category = "Finished record"
        detail = " ".join(
            str(d[k])
            for k in ("profile", "mode", "kind", "seed")
            if k in d and type(d[k]) in (str, int)
        )
        if name.endswith(".interrupted"):
            detail = "Interrupted before data capture"
        dest = out / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        if dest.exists() and digest(dest) != key:
            raise ValueError("archive conflict " + name)
        if not dest.exists():
            shutil.copyfile(source, dest)
        result.append([version, name, category, detail, key])
    return result


def sensor_snapshot(repeat):
    snapshot = audit(ROOT / "reports/v15/trials")
    if snapshot != read(ROOT / "reports/v15/audit.json"):
        raise ValueError("sensor audit changed")
    actual = {r["file"]: (r["sha256"], r["complete"]) for r in snapshot["attempts"]}
    expected = {
        f"{r['key'].split('/')[-1]}-{r['number']}.json.gz": (r["sha256"], r["recorded"])
        for r in repeat
        if r["key"].startswith("v15/")
    }
    if actual != expected:
        raise ValueError("sensor attempts differ from the campaign")
    return snapshot["attempts"]


def build(out, folder, qa=False):
    coverage = {}
    if qa:
        if not out.resolve().is_relative_to(Path("/tmp")) or (out / ".git").exists():
            raise ValueError("QA builds are temporary only")
        if (
            (out / "repeat-ledger.json").exists()
            or (out / "reports/v15").exists()
            or any(out.glob("demo-v15.*"))
        ):
            raise ValueError("QA directory contains withheld data")
        access = []
        probes = {}
        array = []
        repeat = []
        fresh = []
        comparison = []
        availability = {}
    else:
        repeat = verify_repeats(folder)
        fresh = sensor_snapshot(repeat)
        area = ROOT / "reports/v15"
        scan = array_audit(area / "array")
        ledger = read(area / "array.json")
        if any(scan[k] != ledger[k] for k in scan):
            raise ValueError("range results differ from recordings")
        array = scan["attempts"]
        cell = cell_report()
        if cell != read(area / "cell.json"):
            raise ValueError("contact evidence differs from raw recordings")
        renderer_snapshot(cell["renderer"])
        access = cell["access"]["attempts"]
        study = probe_report()
        if study != read(area / "probe.json") or not all(
            v["ready"] for v in study.values()
        ):
            raise ValueError("Point or CPU recordings incomplete or changed")
        probes = {k: v["attempts"] for k, v in study.items()}
        changed = changed_audit(area / "retests")["attempts"]
        coverage = totals(read(area / "repeats.json"), changed, study)
        study = crosscheck(area / "comparison")
        availability = analyze(area)
        if study != read(area / "comparison.json") or availability != read(
            area / "availability.json"
        ):
            raise ValueError("supplemental evidence differs from raw recordings")
        comparison = study["attempts"]
    if not qa and ((out / ".git").exists() or (out / "index.html").exists()):
        raise ValueError("build into an empty staging directory")
    out.mkdir(exist_ok=True, parents=True)
    if (
        qa
        and (out / "index.html").is_file()
        and "INTERNAL QA" not in (out / "index.html").read_text()
    ):
        raise ValueError("refusing to replace an existing site")
    records = archives(out)
    if repeat:
        (out / "repeat-ledger.json").write_text(json.dumps(repeat, indent=2) + "\n")
    for group, r in (
        (group, r)
        for group, rows in (
            ("trials", fresh),
            ("comparison", comparison),
            ("array", array),
            ("access", access),
            *probes.items(),
        )
        for r in rows
    ):
        name = f"reports/v15/{group}/" + r["file"]
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, out / name)
        records.append(
            [
                15,
                name,
                "Finished record" if r["complete"] else "Incomplete / failed",
                r["name"],
                r["sha256"],
            ]
        )
    if not qa:
        # Include summaries and excluded traces too. Do not add archive file counts to trial totals.
        indexed = {record[1] for record in records}
        for line in (ROOT / "SUBMISSION.sha256").read_text().splitlines():
            key, name = line.split("  ", 1)
            if not name.startswith("reports/v15/") or not name.endswith(
                (".json", ".json.gz", ".jsonl")
            ):
                continue
            if digest(ROOT / name) != key:
                raise ValueError(name)
            if name in indexed:
                if digest(out / name) != key:
                    raise ValueError("export mismatch " + name)
                continue
            target = out / name
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / name, target)
            label = (
                "Summary"
                if len(Path(name).parts) == 3 or name.endswith(".jsonl")
                else "Supporting trace"
            )
            records.append([15, name, label, Path(name).parts[2], key])
        shutil.copyfile(area / "poster.png", out / "poster.png")
    a = ROOT / "reports/v13/review.html"
    b = ROOT / "reports/v14/review.html"
    old = a.read_text()
    new = b.read_text()
    film = between(old, '<div class="filmgrid">', '<div id="totals"')
    intro = between(new, '<div class="row"><label>Vehicle', '<section id="bench">')
    data = json.loads(
        re.search(
            '<script id="dataset" type="application/json">(.*?)</script>', old, re.S
        )[1]
    )
    motion = between(old, "const options=", '$("movie").onclick') + between(
        old, "function response()", "function transfer()"
    )
    motion = motion.replace("trials/", "reports/v13/trials/").replace(
        "../v9/worlds/", "reports/v9/worlds/"
    )
    logic = (
        between(new, "const all=audit.attempts", "</script>")
        .replace('href="trials/', 'href="reports/v14/trials/')
        .replace("../v13/trials/", "reports/v13/trials/")
    )

    logic = (
        logic[: logic.index("$('summary').innerHTML")]
        + logic[logic.index("const controls=") :]
    )
    fragments = {"FILM": film, "COMPARE": intro}
    for key, first, last in [
        ("BENCH", "bench", "entry"),
        ("ENTRY", "entry", "transfer"),
        ("TRANSFER", "transfer", "availability"),
        ("AVAILABILITY", "availability", "logs"),
    ]:
        fragments[key] = between(
            new, f'<section id="{first}">', f'<section id="{last}">'
        )
    fragments["LOGS"] = between(new, '<section id="logs">', "</main>").replace(
        'href="audit.json"', 'href="reports/v14/audit.json"'
    )
    movie = b.parent if qa else ROOT / "reports/v15"
    fragments["TRANSCRIPT"] = "".join(
        "<p>" + html.escape(line) + "</p>"
        for line in (movie / ("demo.vtt" if qa else "final.vtt"))
        .read_text()
        .splitlines()[1:]
        if line and "-->" not in line
    )
    doc = (HERE / "index.html").read_text()
    for key, s in fragments.items():
        doc = doc.replace("@@" + key + "@@", s)
    if "@@" in doc:
        raise ValueError("unfilled section")
    if qa:
        doc = doc.replace('href="repeat-ledger.json"', 'href="#reproduce"')
        doc = doc.replace(
            '<main id="content"',
            '<div id="draft">INTERNAL QA · Historical measurements only · Repeats pending · Do not publish</div><main id="content"',
        )
    if not qa:
        doc = doc.replace('id="video"', 'id="video" poster="poster.png"')
        doc = doc.replace("tree/drawerrr-v14", "tree/drawerrr-v15")
        doc = doc.replace("demo-v14.", "demo-v15.").replace(
            "V14 · Bella", "V15 · Bella"
        )
        for ext in ("mp4", "vtt"):
            shutil.copyfile(movie / ("final." + ext), out / ("demo-v15." + ext))
    for ext in ("mp4", "vtt"):
        shutil.copyfile(b.parent / ("demo." + ext), out / ("demo-v14." + ext))
    selected = {k: data[k] for k in ("films", "telemetry", "handoff")}
    selected["rows"] = [
        r for r in data["rows"] if r["name"].startswith("film") and r["complete"]
    ]
    bundle = dict(
        data=selected,
        audit=read(b.parent / "audit.json"),
        files=records,
        fresh=fresh,
        supplemental=comparison,
        array=array,
        access=access,
        probes=probes,
        availability=availability.get("summary", {}),
        repeat=repeat,
        coverage=coverage,
        stops=[read(ROOT / f"reports/v{v}/audit.json")["rows"] for v in (8, 10)],
    )
    (out / "data.js").write_text(
        "const evidence="
        + json.dumps(bundle, allow_nan=False, separators=(",", ":")).replace(
            "<", "\\u003c"
        )
        + ";"
    )
    (out / "review.js").write_text(
        (HERE / "review.js")
        .read_text()
        .replace("/*CAMERAS*/", motion)
        .replace("/*MEASUREMENTS*/", logic)
    )
    shutil.copyfile(HERE / "review.css", out / "review.css")
    (out / "index.html").write_text(doc)
    print("Archived evidence files", len(records), "repeats", len(repeat))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--campaign", type=Path, required=True)
    parser.add_argument("--qa", action="store_true")
    args = parser.parse_args()
    build(args.out, args.campaign, args.qa)
