"""Build the reviewed snapshot from an explicit SHA-256 manifest, never a directory walk."""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "SUBMISSION.sha256"
FORBIDDEN = {".git", ".aws", ".codex", ".agents", "__pycache__", "node_modules",
             ".next", ".venv", ".env", ".env.local", "hermes-agent"}
PRIVATE = re.compile(
    r"AKIA[A-Z0-9]{16}|BEG" r"IN [^\n]*PRIVATE KEY|sk-[\w-]{18,}|gh[pousr]_\w{15,}|"
    r"\d{7,}:[\w-]{25,}|/ho" r"me/[^/ ]+/|/mnt/[a-z]/|(?<![\w.-])[\w.-]+@[\w.-]+\.(?:com|net|org)\b|"
    r"https?://[^/\s]+:[^/\s]+@|[A-Za-z]:\\Users\\"
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def snapshot():
    manifest = (ROOT / MANIFEST).read_bytes()
    files = {MANIFEST: manifest}
    for line in manifest.decode("utf-8").splitlines():
        digest, name = line.split("  ", 1)
        item = PurePosixPath(name)
        require(not item.is_absolute() and ".." not in item.parts and str(item) == name
                and ":" not in name and "\\" not in name and name not in files, name)
        require(not FORBIDDEN.intersection(item.parts) and item.suffix.lower() not in
                {".key", ".pem", ".db", ".log", ".sqlite", ".sqlite3", ".csv", ".zip"}
                and item.name != "DRAWERRR_HANDOFF.md", name)
        path = ROOT / item
        require(path.resolve() == path and path.is_file(), name)
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == digest, f"Unexpected content in {name}")
        if path.suffix not in {".jpg", ".png", ".mp4"} and name not in {"reports/v13/narration.mp3", "reports/v14/narration.mp3", "reports/v15/narration.mp3", "reports/v15/briefing.mp3", "reports/v15/final.mp3"}:
            if path.suffix == ".gz":
                require(name.startswith(("reports/v12/", "reports/v13/trials/", "reports/v14/trials/", "reports/v14/pilots/", "reports/v15/trials/", "reports/v15/comparison/", "reports/v15/pilots/", "reports/v15/retests/", "reports/v15/beam_pilots/", "reports/v15/array/", "reports/v15/cadence/", "reports/v15/renderer/", "reports/v15/access/", "reports/v15/affinity/", "reports/v15/default/", "reports/v15/scatter/", "reports/v15/reference/", "reports/v15/shortfall/runs/v14/", "reports/v16/runs/", "reports/v16/integration/", "reports/v17/matched/", "reports/v17/live/", "reports/v17/diagnostics/", "reports/v17/comparison/")) and name.endswith(".json.gz"), name)
                # Preserve the empty marker from the interrupted first block.
                if not data and name == "reports/v15/trials/vacuum_low_both-3.json.gz":
                    files[name] = data
                    continue
                record = json.loads(gzip.decompress(data))
                # Check raw camera pixels by fixed shape and digest. Scan all JSON metadata.
                for key, payload in record.pop("frames", {}).items():
                    pixels = base64.b64decode(payload, validate=True)
                    require(len(pixels) == 160 * 96 * 4 and
                            hashlib.sha256(pixels).hexdigest() == key, name)
                if name.startswith("reports/v13/") and "views" in record:
                    views = record.pop("views")
                    require(set(views) == {"rgb", "external"}, name)
                    for images in views.values():
                        for stamp, frame in images.items():
                            require(stamp.isdecimal() and len(base64.b64decode(frame, validate=True)) == 640*384*3, name)
                content = json.dumps(record, ensure_ascii=False).encode("utf-8")
            else:
                content = data
            require(not PRIVATE.search(content.decode("utf-8")), f"Review private content in {name}")
        files[name] = data
    require(files["README.md"] == files["README_DRAWERRR.md"], "Wrong landing page")
    for name, data in files.items():
        if not name.endswith(".md"):
            continue
        for link in re.findall(r"\]\(([^)]+)\)", data.decode()):
            if link.startswith(("https://", "http://", "#")):
                continue
            target = ((ROOT / name).parent / link.split("#")[0]).resolve().relative_to(ROOT)
            require(str(target) in files or any(p.startswith(str(target) + "/") for p in files),
                    f"Broken link in {name}: {link}")
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New ZIP path. Omit to verify only.")
    args = parser.parse_args()
    files = snapshot()
    print(f"{len(files)} files including the manifest")
    if args.output:
        with ZipFile(args.output, "x") as archive:
            for name, data in sorted(files.items()):
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
                archive.writestr(info, data, compress_type=ZIP_DEFLATED)
        with ZipFile(args.output) as archive:
            require(archive.testzip() is None and all(archive.read(k) == v for k, v in files.items()),
                    "ZIP verification failed")
        print(hashlib.sha256(args.output.read_bytes()).hexdigest(), args.output)


if __name__ == "__main__":
    main()
