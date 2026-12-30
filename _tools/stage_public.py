#!/usr/bin/env python3
"""Stage the public files for GitHub Pages.

On 2026-12-07, the legacy Pages build with .nojekyll was found to serve
repo files such as internal scripts, Git hooks and Markdown docs. The CEO
chose to switch to pages.yml and upload only the files staged here.

An unknown kind stops staging before any copy so it gets reviewed and the
site keeps its last good version. The JSON list only allows updater.json,
updater-gh.json, updater-windows.json, updater-windows-gh.json and latest.json.
Installed apps need those five feeds for auto-update. The text list only
allows robots.txt, llms.txt, the IndexNow key and font licences. These narrow
lists keep other data and notes from going public by accident.
"""

import argparse
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile


SITE = Path(__file__).resolve().parent.parent
SKIP_DIRS = ("_tools/", ".githooks/", ".github/", "docs/")
SKIP_FILES = {".gitignore", ".nojekyll", "tools/shoot-hero.sh"}
SERVE_EXTENSIONS = {
    ".html", ".css", ".js", ".xml", ".jpg", ".jpeg", ".png", ".webp",
    ".avif", ".gif", ".svg", ".ico", ".woff", ".woff2", ".ttf", ".otf",
    ".mp4", ".webm", ".mov", ".m4v", ".pdf", ".webmanifest",
}
SERVE_FILES = {
    "CNAME", "robots.txt", "llms.txt", "updater.json", "updater-gh.json",
    "updater-windows.json", "updater-windows-gh.json", "latest.json",
}
INDEXNOW_KEY = re.compile(r"[0-9a-f]{32}\.txt")


def raise_walk_error(error):
    raise error


def candidate_files(root):
    if not root.is_dir():
        raise ValueError(f"ROOT must be a directory: {root}")

    # Git worktrees can have a .git file, and ROOT can be a subdirectory.
    if any((parent / ".git").exists() for parent in (root, *root.parents)):
        git = ["git", "-C", str(root)]
        probe = subprocess.run(
            git + ["rev-parse", "--is-inside-work-tree"],
            capture_output=True, env={**os.environ, "LC_ALL": "C"},
        )
        if probe.stdout.strip() == b"true":
            tracked = subprocess.check_output(git + ["ls-files", "-z"])
            return sorted(set(os.fsdecode(tracked).split("\0")) - {""})
        if probe.returncode and not probe.stderr.startswith(b"fatal: not a git repository"):
            raise ValueError(os.fsdecode(probe.stderr).strip())

    paths = []
    for directory, dirs, files in os.walk(root, onerror=raise_walk_error):
        if ".git" in dirs:
            dirs.remove(".git")
        folder = Path(directory)
        links = [name for name in dirs if (folder / name).is_symlink()]
        paths.extend((folder / name).relative_to(root).as_posix() for name in files + links)
    return sorted(paths)


def stage(root, out):
    if out is not None and (out.is_symlink() or
                            (out.exists() and (not out.is_dir() or any(out.iterdir())))):
        raise ValueError(f"OUT must be missing or an empty directory: {out}")

    serve = []
    skipped = 0
    unknown = []
    for name in candidate_files(root):
        path = PurePosixPath(name)
        extension = path.suffix
        if name.startswith(SKIP_DIRS) or name in SKIP_FILES or name.endswith(".md"):
            skipped += 1
        elif (name.startswith("tools/background-remover/")
                and (extension in {".mjs", ".wasm", ".bin", ".json"}
                     or path.name == "LICENSE" or path.name.startswith("LICENSE-"))):
            serve.append(name)
        elif (extension in SERVE_EXTENSIONS or name in SERVE_FILES
              or INDEXNOW_KEY.fullmatch(name)
              or (name.startswith("fonts/") and name.endswith(".txt"))
              # The home page's fonts are served with their licence beside them, as the Open Font License asks.
              or (name.startswith("assets/") and path.name == "OFL.txt")):
            serve.append(name)
        else:
            unknown.append(name)

    if unknown:
        for name in unknown:
            print(f"unknown kind, not published: {name} "
                  "(add it to SERVE or SKIP with a reason)", file=sys.stderr)
        return 1

    # Reject links and missing files before copying any public file.
    for name in serve:
        source = root / name
        if source.resolve() != source or not source.is_file():
            raise ValueError(f"expected a regular file without symlinks: {name}")

    import offer
    import sale_clock
    if out is None:
        # The prices are filled in on the copy, so a bad price mark must stop the push and not the publish after it.
        with tempfile.TemporaryDirectory() as scratch:
            for name in serve:
                if name.endswith((".html", ".js", ".txt")):
                    (Path(scratch) / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(root / name, Path(scratch) / name)
            offer.render_site(Path(scratch), sale_clock.now())
        print(f"would stage {len(serve)} files, skip {skipped}")
        return 0

    out.mkdir(parents=True, exist_ok=True)
    for name in serve:
        target = out / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, target)
    offer.render_site(out, sale_clock.now())
    print(f"staged {len(serve)} files, skipped {skipped}")
    return 0


def selftest():
    served = {
        "index.html", "a/b/index.html", "og.png", "CNAME", "updater.json",
        "updater-gh.json", "updater-windows.json", "updater-windows-gh.json",
        "latest.json", "robots.txt", "llms.txt", "0123456789abcdef" * 2 + ".txt",
        "fonts/OFL-X.txt", "assets/crisp-home/x/OFL.txt", "tools/a/index.html", "tools/a/x.js",
        "tools/background-remover/vendor/x.mjs", "tools/background-remover/vendor/x.wasm",
        "tools/background-remover/vendor/LICENSE", "tools/background-remover/models/LICENSE-x",
        "tools/background-remover/models/x.bin", "tools/background-remover/models/x.json",
    }
    skipped = {
        "_tools/x.py", "tools/shoot-hero.sh", ".githooks/pre-push",
        ".github/workflows/x.yml", "docs/a.md", "docs/private.html", "README.md",
        "notes.md", "fonts/README.md", "tools/a/LICENSE-x.md", ".gitignore", ".nojekyll",
        "tools/background-remover/vendor/LICENSE-x.md",
    }
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory).resolve()
        root = directory / "source"
        out = Path(directory) / "public"
        for name in served | skipped:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode("utf-8") + b"\x00\xff\r\n")

        base_command = [sys.executable, str(Path(__file__).resolve()), "--root", str(root)]
        check_command = base_command + ["--check"]
        paths_before = set(Path(directory).rglob("*"))
        result = subprocess.run(check_command, capture_output=True, text=True)
        summary = f"would stage {len(served)} files, skip {len(skipped)}"
        if result.returncode != 0 or result.stdout.strip() != summary:
            raise ValueError(f"selftest check of clean source failed: {result.stdout}{result.stderr}")
        if set(Path(directory).rglob("*")) != paths_before:
            raise ValueError("selftest check wrote files on a clean source")

        command = base_command + [str(out)]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode != 0:
            raise ValueError(f"selftest could not stage public files: {result.stderr}")
        staged = {path.relative_to(out).as_posix() for path in out.rglob("*")
                  if path.is_file()}
        if staged != served:
            raise ValueError(f"selftest staged the wrong paths: {sorted(staged ^ served)}")
        for name in served:
            if (out / name).read_bytes() != (root / name).read_bytes():
                raise ValueError(f"selftest changed file bytes: {name}")

        import sale_clock
        fixture = '<meta charset="utf-8"><body><span data-launch-price data-full-price="$29.99">$29.99</span></body>'
        (root / "index.html").write_text(fixture)
        for when, price in (("2026-12-15T12:00:00Z", "$9.99"), ("2026-12-25T05:00:00Z", "$9.99"), ("2027-02-01T05:00:00Z", "$29.99")):
            shutil.rmtree(out)
            with sale_clock.at(sale_clock.parse(when)):
                assert stage(root, out) == 0
            assert f">{price}</span>" in (out / "index.html").read_text()
            assert (root / "index.html").read_text() == fixture
        shutil.rmtree(out)
        (root / "index.html").write_text(fixture.replace('data-full-price="$29.99"', 'data-full-price="$18"'))
        result = subprocess.run(check_command, capture_output=True, text=True)
        if result.returncode != 1 or "unknown price template" not in result.stderr:
            raise ValueError("selftest: a price mark that stops the publish passed the check before the push")
        (root / "index.html").write_text(fixture)
        out.mkdir()
        for name in ("data.json", "notes.txt", "secrets.env", "tools/x.sh", "a.xyz",
                     "tools/a/x.json", "tools/a/x.wasm", "tools/a/LICENSE",
                     "tools/a/LICENSE-x", "tools/a/x.bin", "tools/a/x.mjs"):
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("test fixture\n", encoding="utf-8")
            message = f"unknown kind, not published: {name} (add it to SERVE or SKIP with a reason)"
            paths_before = set(Path(directory).rglob("*"))
            for test_command in (command, check_command):
                result = subprocess.run(test_command, capture_output=True, text=True)
                if result.returncode != 1 or message not in result.stderr.splitlines():
                    raise ValueError(f"selftest failed to report unknown file: {name}")
                if set(Path(directory).rglob("*")) != paths_before:
                    raise ValueError(f"selftest wrote files despite unknown file: {name}")
            path.unlink()
    print("selftest ok")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=SITE, metavar="ROOT")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("out", nargs="?", type=Path, metavar="OUT")
    mode.add_argument("--check", action="store_true", help="check public files without copying")
    mode.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    try:
        if args.selftest:
            return selftest()
        return stage(args.root.resolve(), args.out)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
