#!/usr/bin/env python3
"""Catch internal files before GitHub Pages serves them.

On 2026-12-07, two internal documents were found on the live site. The legacy
GitHub Pages builder serves tracked files as-is because .nojekyll is present.
_tools/ and .githooks/ are still public and are allowed here only until the
deploy-path decision.
"""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parent.parent
ALLOWED_DIRECTORIES = {"_tools", ".githooks", ".github"}
ALLOWED_MARKDOWN = {"README.md", "fonts/README.md"}
SCRIPT_ALLOWLIST = {
    "tools/shoot-hero.sh": "Re-shoot script with no secrets. Moving it is out of scope.",
}
INTERNAL_SUFFIXES = (".sh", ".py", ".ipynb", ".log", ".tsv", ".csv", ".env", ".key", ".pem")


def published_files(root):
    git = ["git", "-C", str(root)]
    worktree = subprocess.run(
        git + ["rev-parse", "--is-inside-work-tree"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if worktree.returncode == 0 and worktree.stdout.strip() == b"true":
        # NUL separators keep spaces and other special characters in file names.
        tracked = subprocess.check_output(git + ["ls-files", "-z"])
        return set(os.fsdecode(tracked).split("\0")) - {""}

    files = set()
    for directory, subdirs, names in os.walk(root):
        if Path(directory) == root and ".git" in subdirs:
            subdirs.remove(".git")
        files.update((Path(directory) / name).relative_to(root).as_posix() for name in names)
    return files


def is_internal(path):
    directory, _, _ = path.partition("/")
    if path.startswith("docs/"):
        return True
    if directory in ALLOWED_DIRECTORIES and "/" in path:
        return False
    if path.lower().endswith(".md"):
        return path not in ALLOWED_MARKDOWN
    return path.lower().endswith(INTERNAL_SUFFIXES) and path not in SCRIPT_ALLOWLIST


def check(root, report=print):
    files = published_files(root)
    internal = sorted(path for path in files if is_internal(path))
    for path in internal:
        display_path = path.replace("\r", "\\r").replace("\n", "\\n")
        report(f"internal file would be published: {display_path}")
    if internal:
        return 1
    report(f"public files check passed for {len(files)} files")
    return 0


def selftest():
    allowed = (
        "index.html", "README.md", "fonts/README.md", "_tools/notes.md",
        "_tools/gate.py", ".githooks/README.md", ".githooks/check.sh",
        ".github/workflows/check.py", "tools/shoot-hero.sh", ".git/config.env",
    )
    blocked = (
        "notes.md", "nested/README.md", "docs/index.html", "nested/notes.MD",
        "tools/other.sh", "nested/tools/shoot-hero.sh", ".env",
        *(f"scripts/x{suffix}" for suffix in INTERNAL_SUFFIXES),
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for name in allowed:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        output = []
        if check(root, output.append) != 0 or len(output) != 1:
            print(f"public files selftest failed on the allowed tree: {output}")
            return 1
        for name in blocked:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            output.clear()
            if check(root, output.append) != 1 or output != [f"internal file would be published: {name}"]:
                print(f"public files selftest failed for {name}: {output}")
                return 1
            path.unlink()
    print("public files selftest passed")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", nargs="?", type=Path, default=ROOT)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    root = args.root.resolve()
    if not root.is_dir():
        parser.error(f"root is not a directory: {root}")
    return check(root)


if __name__ == "__main__":
    raise SystemExit(main())
