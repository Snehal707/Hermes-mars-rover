"""Private, portable repeat archive. Only the approved trace bytes and ledger fields."""

import argparse
import base64
import gzip
import hashlib
import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from package_submission import PRIVATE
from repeat_v15 import checked_path, read
from statistics_v15 import DATA, check, generate

from scripts.score_evidence import verify

FIELDS = {
    "key",
    "number",
    "trace",
    "sha256",
    "recorded",
    "code",
    "origin",
    "sources",
    "error",
}
LIMIT = 64 * 1024 * 1024
LEDGER = "attempts.jsonl"


def identify(row, frozen):
    verify(
        row.keys() <= FIELDS
        and all(row[k] == frozen[k] for k in ("key", "number", "sha256")),
        "attempt identity",
    )
    verify(re.fullmatch(r"[a-z0-9-]+\.json(?:\.gz)?", row["trace"]), "trace name")
    verify(
        type(row["recorded"]) is bool
        and row.get("sources") in (True, False, None)
        and row.get("origin") in (None, "initial series")
        and row.get("error") in (None, "ValueError", "Interrupted")
        and row.get("code") in (None, 0, 1),
        "attempt metadata",
    )
    return f"runs/{row['key']}/{row['number']}/{row['trace']}"


def privacy(data, name, row):
    if not data and row.get("error") == "Interrupted" and not row["recorded"]:
        return
    d = json.loads(gzip.decompress(data) if name.endswith(".gz") else data)
    if isinstance(d.get("frames"), dict):
        for key, payload in d.pop("frames").items():
            pixels = base64.b64decode(payload, validate=True)
            verify(
                len(pixels) == 160 * 96 * 4
                and hashlib.sha256(pixels).hexdigest() == key,
                name,
            )
    if row["key"].startswith("v13/") and "views" in d:
        views = d.pop("views")
        verify(set(views) == {"rgb", "external"}, name)
        for images in views.values():
            for stamp, payload in images.items():
                verify(
                    stamp.isdecimal()
                    and len(base64.b64decode(payload, validate=True)) == 640 * 384 * 3,
                    name,
                )
    verify(
        not PRIVATE.search(json.dumps(d, ensure_ascii=False)), "privacy review " + name
    )


def put(z, name, data):
    verify(len(data) <= LIMIT, "oversized trace")
    info = ZipInfo(name)
    info.create_system = 3
    info.external_attr = 0o100600 << 16
    z.writestr(info, data, compress_type=ZIP_DEFLATED)


def pack(home, output, expected):
    lines = checked_path(home, LEDGER).read_text().splitlines()
    with TemporaryDirectory(dir=output.parent) as work:
        target = Path(work) / "private.zip"
        with ZipFile(target, "x") as z:
            metadata = []
            for line, frozen in zip(lines, expected["rows"], strict=True):
                row = {k: v for k, v in json.loads(line).items() if k in FIELDS}
                name = identify(row, frozen)
                data = checked_path(home, name).read_bytes()
                verify(
                    hashlib.sha256(data).hexdigest() == row["sha256"], "trace changed"
                )
                privacy(data, name, row)
                put(z, name, data)
                metadata.append(json.dumps(row, sort_keys=True) + "\n")
            put(z, LEDGER, "".join(metadata).encode())
        os.link(target, output)


def unpack(source, home, expected):
    # Derive all destination names from validated rows. Never use extractall.
    with ZipFile(source) as z:
        names = z.namelist()
        verify(
            len(names) == len(set(names)) == len(expected["rows"]) + 1
            and all(i.file_size <= LIMIT for i in z.infolist()),
            "archive shape",
        )
        ledger = z.read(LEDGER)
        for line, frozen in zip(ledger.splitlines(), expected["rows"], strict=True):
            row = json.loads(line)
            name = identify(row, frozen)
            raw = z.read(name)
            verify(hashlib.sha256(raw).hexdigest() == frozen["sha256"], "trace digest")
            path = checked_path(home, name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(raw)
        with (home / LEDGER).open("xb") as out:
            out.write(ledger)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("archive", type=Path)
    cli.add_argument("--pack", type=Path, help="private campaign, write a new ZIP")
    args = cli.parse_args()
    os.umask(0o077)
    expected = read(DATA)
    check(expected)
    if args.pack:
        pack(args.pack.resolve(), args.archive, expected)
    else:
        with TemporaryDirectory() as work:
            home = Path(work).resolve()
            unpack(args.archive, home, expected)
            verify(generate(home) == expected, "replayed measurements differ")
        print(
            "Matched all 3,169 attempts, including 357 without credit. Original coverage remains incomplete."
        )
