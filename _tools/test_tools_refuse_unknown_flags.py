#!/usr/bin/env python3
"""Check writer arguments on private copies of the historical and current site."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

import own_git  # noqa: F401  (first: this file runs git in its own folders)
from landing_pages import prepare_facts
import llms_txt
from test_end_sale import copy_fixture, copy_site


SITE = Path(__file__).resolve().parent.parent
BASE = "cf774fb2c9646d837e03d0a9e23e9a7f1fb7eaa8"
EXTRA = "extra-argument"
# Keep the base read checks on the same side of the sale cutover.
BASE_TIME = "2026-12-02T08:00:00Z"
RUN_AT_BASE_TIME = """\
import runpy
import sys
sys.path.insert(0, '_tools')
import sale_clock
sys.argv.pop(0)
with sale_clock.at(sale_clock.parse(sys.argv.pop(1))):
    runpy.run_path(sys.argv[0], run_name='__main__')
"""
# Use an actual mode and fill any positional slots before adding a stray word.
# The last column uses the read-only mode where one exists.
WRITERS = {
    "byline.py": ((), ("--check",), ("--check",)),
    "dateline.py": ((), (), ("--check",)),
    "de_pages.py": ((), (), ("--check",)),
    "dedash.py": ((), (".", "--apply"), (".",)),
    "faq_headings.py": ((), (".", "--apply"), (".",)),
    "faq_jsonld.py": ((), ("--write",), ("--check",)),
    "gate_read_dates.py": ((), ("--baseline",), ("--list",)),
    "hub_notes.py": ((), (), ("--check",)),
    "landing_pages.py": ((), (), ("--check",)),
    "lang_pages.py": (("es",), ("es",), ("es", "--home-only", "--check")),
    "llms_txt.py": ((), (), ("--check",)),
    "new_pages.py": ((), (".", "--apply"), (".",)),
    "no_em_dash.py": ((), ("--apply",), ("--check",)),
    "page_dates.py": ((), (), ("--check",)),
    "price_sources.py": ((), ("--baseline",), ()),
    "product_box.py": ((), (), ("--check",)),
    "related_links.py": ((), (), ("--check",)),
    "seo_audit.py": ((), (), ("--stdout",)),
    "shipped_comments.py": ((), ("--write",), ("--check",)),
    "sitemap_dates.py": ((), (), ("--check",)),
    "sitewide_chrome.py": ((), (), ("--check",)),
    "thankyou_xsell.py": ((), (), None),
    "wrap_tables.py": ((), (), ("--check",)),
}
BASE_READ_CODES = {"byline.py": 1, "dateline.py": 1, "page_dates.py": 1,
                   "related_links.py": 1, "sitemap_dates.py": 1, "wrap_tables.py": 1}
CURRENT_READS = {"de_pages.py", "landing_pages.py", "lang_pages.py", "llms_txt.py", "product_box.py", "sitewide_chrome.py"}


def seed_site(folder):
    common = Path(subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        cwd=SITE, text=True).strip())
    seed = folder / "seed"
    subprocess.run(["git", "clone", "--shared", "--no-checkout", "--no-tags", "--quiet",
                    "--template=", str(common), str(seed)], check=True)
    subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "checkout", "--detach",
                    "--quiet", BASE], cwd=seed, check=True)

    # The generators read these engine facts at the job's base.
    sale = json.loads((seed / "_tools/december_prices.json").read_text(encoding="utf-8"))["sale"]
    engine = folder / "backend/crisp_engine/entitlement.py"
    engine.parent.mkdir(parents=True)
    engine.write_text('PRICE_USD = Decimal("29")\nFOUNDING_OFF_USD = Decimal("19.01")\n'
                      f'FREE_EXPORT_CAP_SECONDS = 15\nLAUNCH_ENDS = "{sale["ends"]}"\n', encoding="utf-8")

    home = folder / "home"
    search = Path("ops/search")
    (home / search).mkdir(parents=True)
    for name in ("ARMS.md", "crisp-not-indexed-2026-09-07.md"):
        source = Path.home() / search / name
        if source.is_file():
            shutil.copyfile(source, home / search / name)
    return seed, dict(os.environ, HOME=str(home), GIT_OPTIONAL_LOCKS="0",
                      SITE_TODAY="2026-12-02", CRISP_ALLOW_STALE_READS="0")


def seed_current_site(folder):
    seed = folder / "site"
    copy_site(SITE, seed)
    prepare_facts()
    engine = folder / "backend/crisp_engine/entitlement.py"
    engine.parent.mkdir(parents=True)
    shutil.copyfile(llms_txt.ENGINE, engine)
    return seed


def plant_stale_inputs(site):
    edits = (
        ("best/free-video-upscaler-mac/index.html", r'("dateModified":\s*")[0-9-]+', r"\g<1>2000-01-01"),
        ("sitemap.xml", r"(<lastmod>)[0-9-]+", r"\g<1>2000-01-01"),
        ("learn/what-is-a-video-codec/index.html",
         r"(  <h2>Related</h2>\n  <ul>\n)    <li>[^\n]*\n", r"\1"),
    )
    for name, pattern, replacement in edits:
        path = site / name
        content, count = re.subn(pattern, replacement, path.read_text(encoding="utf-8"), count=1)
        assert count == 1, f"missing test input in {name}"
        path.write_text(content, encoding="utf-8")
    folder = site / "_tools" / "dedash-fixture"
    folder.mkdir()
    sentence = "This short test paragraph has text \u2014 and a second clause with text \u2014 so the report has data. "
    (folder / "index.html").write_text("<p>" + sentence * 3 + "</p>\n", encoding="utf-8")


def seed_script_tags(site):
    """Use the current sale bar, the current nav link and the historical site's own tracking script."""
    from sitewide_chrome import NAV_QUERY, TRACK_RE, add_sale_bar, excludes_sale_bar, kco_for, track_tag

    track = track_tag(site / "track.js")
    for path in site.rglob("*.html"):
        relative = path.relative_to(site)
        if {".git", "_tools"}.intersection(relative.parts):
            continue
        source = path.read_text(encoding="utf-8")
        tagged = NAV_QUERY.sub(r"\1\2", TRACK_RE.sub(track, source))
        # the company block gained the /support/ line (2026-12-21); a historical page takes exactly that block
        block = kco_for(SITE / relative)
        tagged = tagged.replace(re.sub(r'<li><a href="https://crispvideo\.app/support/">[^<]*</a></li>', "", block), block)
        if not excludes_sale_bar(relative):
            tagged = add_sale_bar(tagged)
        if tagged != source:
            path.write_text(tagged, encoding="utf-8")


def seed_hero_label(site):
    home = site / "index.html"
    source = home.read_text(encoding="utf-8")
    old = "Download free for Windows</a><!-- windows-hero:end -->"
    new = "Download for Windows</a><!-- windows-hero:end -->"
    assert source.count(old) == 1, "missing historical Windows hero label"
    home.write_text(source.replace(old, new, 1), encoding="utf-8")


def snapshot(site):
    files = {}

    def scan(directory, prefix):
        with os.scandir(directory) as entries:
            for entry in entries:
                name = prefix + entry.name
                if entry.is_dir(follow_symlinks=False):
                    scan(entry.path, name + "/")
                elif entry.is_file():
                    with open(entry.path, "rb") as source:
                        digest = sha256(source.read()).digest()
                    files[name] = digest, entry.stat().st_mtime_ns

    scan(site, "")
    return files


def tree_hash(files):
    digest = sha256()
    for name, (content, _) in sorted(files.items()):
        digest.update(os.fsencode(name) + b"\0" + content)
    return digest.hexdigest()


def run_case(seed, before, environment, script, args, *, at_base_time=False):
    with TemporaryDirectory(prefix="case-", dir=seed.parent) as folder:
        site = Path(folder)
        site.rmdir()
        copy_fixture(seed, site)
        command = [sys.executable, "-B"]
        if at_base_time:
            command.extend(("-c", RUN_AT_BASE_TIME))
        command.append(f"_tools/{script}")
        if at_base_time:
            command.append(BASE_TIME)
        result = subprocess.run([*command, *args], cwd=site,
                                env=environment, capture_output=True, timeout=180)
        after = snapshot(site)
    wrote = sum(before.get(name) != after.get(name) for name in before.keys() | after.keys())
    return result, tree_hash(before), tree_hash(after), wrote


def cases():
    for script, (required, writing, reading) in WRITERS.items():
        yield script, ("--help",), "help", 0
        yield script, ("-h",), "help", 0
        yield script, (*required, "--chek"), "error", 2
        yield script, (*writing, EXTRA), "error", 2
        if writing != required:
            yield script, (*writing, "--chek"), "error", 2
        if reading is not None:
            yield script, reading, "read", BASE_READ_CODES.get(script, 0)


def is_usage(output):
    lines = output.splitlines()
    return len(lines) == 1 and lines[0].startswith(b"usage: ")


def check_case(seed, before, environment, script, args, mode, expected, *, historical=True):
    base_read = historical and mode == "read"
    result, before_hash, after_hash, wrote = run_case(seed, before, environment, script, args, at_base_time=base_read)
    valid = (result.returncode == expected and before_hash == after_hash
             and (base_read or not wrote)
             and (mode != "help" or (result.stdout.startswith(b"usage: ") and not result.stderr))
             and (mode != "error" or (is_usage(result.stderr) and not result.stdout)))
    if not valid:
        command = " ".join((script, *args))
        return (f"{command} [{mode}] exit {result.returncode}, expected {expected}, "
                f"{wrote} files touched, hash {'same' if before_hash == after_hash else 'changed'}")


def main():
    with TemporaryDirectory(prefix="crisp-writer-flags-") as folder:
        seed, environment = seed_site(Path(folder))
        current = seed_current_site(Path(folder) / "current")
        current_environment = environment.copy()
        current_environment.pop("SITE_TODAY")
        # These five read cases check flag handling. Other checks cover freshness.
        current_environment["CRISP_ALLOW_STALE_READS"] = "1"
        plant_stale_inputs(seed)
        seed_script_tags(seed)
        seed_hero_label(seed)
        for source in (SITE / "_tools").glob("*.py"):
            shutil.copyfile(source, seed / "_tools" / source.name)
        shutil.copyfile(SITE / "sale-bar.js", seed / "sale-bar.js")
        record = SITE / "_tools" / "price_change.json"
        if record.is_file():
            shutil.copyfile(record, seed / "_tools" / record.name)
        # Each case gets a fresh copy of an immutable seed. Compare every
        # output file and mtime to that seed's snapshot.
        before = snapshot(seed)
        current_before = snapshot(current)
        failures = []
        for script, args, mode, expected in cases():
            if mode == "read" and script in CURRENT_READS:
                failure = check_case(current, current_before, current_environment,
                                     script, args, mode, expected, historical=False)
            else:
                failure = check_case(seed, before, environment, script, args, mode, expected)
            if failure:
                failures.append(failure)
    if failures:
        print("FAIL writer flags | " + " | ".join(failures))
        return 1
    print(f"PASS writer flags for {len(WRITERS)} tools")
    return 0


if __name__ == "__main__":
    sys.exit(main())
