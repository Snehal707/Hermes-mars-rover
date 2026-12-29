"""Restore unpinned UI dependencies from the nearest archived Git revision."""

import argparse
import subprocess
from pathlib import Path

from repeat_v15 import ROOT, digest, env, plans, read, source_tree


def restore(home, repo, job):
    version = job["version"]
    revision = {2: "8ba731d", 4: "8ba731d", 5: "8d2d90d", 6: "8dbdbdb"}[version]
    ref = read(ROOT / job["source"])["sha256"]
    root = source_tree(job, home)
    dash = root / "dashboard"
    tree = (
        subprocess.check_output(
            [
                "git",
                "-C",
                str(repo),
                "ls-tree",
                "-r",
                "--name-only",
                revision,
                "--",
                "dashboard/app",
                "dashboard/components",
                "dashboard/lib",
            ]
        )
        .decode()
        .splitlines()
    )
    for sub in ("app", "components", "lib"):
        for path in (dash / sub).glob("**/*"):
            key = str(path.relative_to(root))
            if path.is_file() and key not in ref and key not in tree:
                # Keep unused later components outside the temporary build.
                old = root / "unused" / key
                old.parent.mkdir(parents=True, exist_ok=True)
                path.rename(old)
    for key in tree:
        if key not in ref:
            path = root / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(
                subprocess.check_output(
                    ["git", "-C", str(repo), "show", revision + ":" + key]
                )
            )
    if not all(digest(root / k) == h for k, h in ref.items()):
        raise ValueError("pinned input changed")
    if not (dash / "node_modules/.bin/next").exists():
        subprocess.run(
            ["npm", "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"],
            cwd=dash,
            env=env(root),
            check=True,
        )
    subprocess.run(["npm", "run", "build"], cwd=dash, env=env(root), check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("home", type=Path)
    parser.add_argument("repo", type=Path)
    parser.add_argument("versions", nargs="+", type=int)
    args = parser.parse_args()
    for j in plans():
        if j["ui"] and j["version"] in args.versions:
            print(j["key"], flush=True)
            try:
                restore(args.home, args.repo, j)
            except subprocess.CalledProcessError:
                print("Build failed", j["key"], flush=True)
