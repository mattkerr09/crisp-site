#!/usr/bin/env python3
"""Offline spelling checks on disposable copies of the site."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import timedelta
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from gate_lang import Document
import llms_txt
from run_site_checks import DEFAULT_JOBS, SPELLING_JOBS
import sale_clock
from sale_clock import parse
from test_end_sale import copy_site, hashes
from us_spelling import SITE, Words, spelling_lines

LOCALES = {"de", "es", "ja", "pt-br"}
COPY_ATTRS = {"alt", "aria-label", "title", "placeholder", "aria-description"}
META_COPY = {"description", "og:title", "og:description", "og:image:alt",
             "twitter:title", "twitter:description", "twitter:image:alt"}
SCHEMA_TEXT = {"name", "alternateName", "description", "headline", "text", "question", "answer",
               "featureList", "knowsAbout", "operatingSystem", "applicationCategory",
               "applicationSubCategory", "processorRequirements", "caption", "keywords"}
ATTRS = re.compile(r"""([^\s=<>/]+)\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)""")
PROTECTED_SCHEMA = re.compile(r'"(?:url|@id|image|sameAs|item|mainEntityOfPage|logo|downloadUrl|installUrl|screenshot)"\s*:\s*')
CHECKS = (
    ("gate_privacy_words.py",),
    ("de_pages.py", "--check"),
    ("gate_de.py",),
    ("gate_jsonld_duplicate_keys.py",),
    ("schema_matches_page.py", "--check"),
    ("no_em_dash.py", "--check"),
    ("shipped_comments.py", "--check"),
    ("gate_sibling_links.py",),
    ("gate_founding.py",),
    ("gate_price_words.py",),
    ("gate_thirdparty.py",),
    ("gate_read_dates.py",),
    ("landing_pages.py", "--check"),
    ("product_box.py", "--check"),
    ("llms_txt.py", "--check"),
    ("hub_notes.py", "--check"),
    ("sitewide_chrome.py", "--check"),
    ("faq_jsonld.py", "--check"),
    ("related_links.py", "--check"),
    ("price_sources.py",),
)
REGRESSIONS = (("de_pages.py", "--check"), ("landing_pages.py", "--check"),
               ("test_end_sale.py",), ("test_home_proof.py",))


def run(site, env, script, *args, expected=None, runner=None):
    cmd = [sys.executable, "-B", str((runner or site) / "_tools" / script), *map(str, args)]
    result = subprocess.run(cmd, cwd=site, env=env, text=True, capture_output=True, timeout=300)
    captured = result.returncode, result.stdout + result.stderr
    if expected is not None:
        require_exit(script, args, captured, expected)
    return captured


def require_exit(script, args, captured, expected):
    status, output = captured
    assert status == expected, f"{script} {' '.join(map(str, args))}: exit {status}\n{output}"


def copy_fixture(source, target):
    # The fixture trees contain regular files. On APFS they can share their
    # starting bytes, and each tree still gets its own writes.
    if sys.platform == "darwin" and not target.exists():
        result = subprocess.run(["/bin/cp", "-cRp", str(source), str(target)], capture_output=True)
        if result.returncode == 0:
            return
        if target.exists():
            shutil.rmtree(target)
    shutil.copytree(source, target)


def full_copy(source, target):
    copy_site(source, target)
    # The sale test copies text files. Add published images and any other
    # site files, including new assets before they are staged by the runner.
    files = subprocess.check_output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
                                    cwd=source).decode().split("\0")
    for name in filter(None, files):
        original, copied = source / name, target / name
        if not copied.exists() and original.is_file() and not original.is_symlink():
            copied.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, copied)


def protected_schema(raw):
    def keep(value, copy=False):
        if isinstance(value, dict):
            return {key: keep(child, copy or key in SCHEMA_TEXT) for key, child in value.items()}
        if isinstance(value, list):
            return [keep(child, copy) for child in value]
        return None if copy and isinstance(value, str) else value

    # Compare the spelling of URLs in source as well as their decoded values.
    urls = []
    for match in PROTECTED_SCHEMA.finditer(raw):
        _, length = json.JSONDecoder().raw_decode(raw[match.end():])
        urls.append(raw[match.start():match.end() + length])
    return keep(json.loads(raw)), urls


def protected_html(raw, localized=False):
    doc = Document(raw)
    signature = []
    for node in doc.root.walk():
        if node.tag.startswith("#"):
            continue
        opening = raw[node.start:node.open_end]
        meta = (node.attrs.get("property") or node.attrs.get("name") or "").lower()
        allowed = COPY_ATTRS | ({"content"} if node.tag == "meta" and meta in META_COPY else set())

        def attribute(match):
            return match[1].lower() + "=<copy>" if match[1].lower() in allowed else match[0]

        signature.append(ATTRS.sub(attribute, opening))
        inside = raw[node.open_end:node.close_start]
        if node.tag == "script" and (node.attrs.get("type") or "").lower() == "application/ld+json":
            signature.append(protected_schema(inside))
        elif node.tag in {"script", "style", "code", "pre", "samp", "kbd"} or (
                not (localized and node.tag == "html") and node.attrs.get("lang")
                and node.attrs["lang"].lower().split("-")[0] != "en"):
            signature.append(inside)
    signature.extend(re.findall(r"<!--.*?-->", raw, re.S))
    return signature


def protection(before, after, changed):
    for rel in changed:
        assert rel.suffix in {".html", ".py", ".json"} or rel.name in {"llms.txt", "llms-full.txt"}, rel
        if rel.suffix == ".html":
            left, right = (root.joinpath(rel).read_bytes().decode() for root in (before, after))
            localized = rel.parts[0] in LOCALES
            assert protected_html(left, localized) == protected_html(right, localized), f"Protected markup changed: {rel}"


def fixture(site, env):
    tools = site / "_tools"
    tools.mkdir(parents=True)
    for file in ("us_spelling.py", "us_spelling_words.json", "gate_lang.py", "gate_price_words.py", "no_em_dash.py",
                 "lang_pages.py", "landing_pages.py", "llms_txt.py", "sitewide_chrome.py", "thankyou_xsell.py",
                 "december_prices.json", "sale_clock.py"):
        shutil.copyfile(SITE / "_tools" / file, tools / file)
    page = site / "index.html"
    old = '''<!doctype html>
<html lang=en><head><title>COLOUR catalogue</title>
<meta content='Grey colour' name=description>
<meta property=og:title content="Grey colour">
<meta name=twitter:description content="Grey colour">
<meta property=og:url content="/colour/">
<link rel=canonical href="https://example.test/colour/?colour=grey">
<style>.colour { color: grey; }</style>
<script>var colour = "grey"; label.textContent = "Colour";</script>
<script type="application/ld+json">
{"name":"Colour licence","url":"https://example.test/colour","@id":"#colour",
 "image":["colour.jpg"],"sameAs":"/colour/","headline":"Colour catalogue",
 "mainEntity":[{"name":"Grey colour?","acceptedAnswer":{"text":"It is col\\u006fur."}}],
 "translation":{"inLanguage":"de","name":"Colour"}}
</script></head><body>
<h1>Colour <em>catalogue</em></h1>
<p>noise denoise promise precise four hour colourful CoLoUr COLOUR Colour colour colours.
 <a href="/learn/colour/" id=colour class="colour grey" data-copy=colour>Colour</a>
 https://example.test/colour/(grey)?q=colour /learn/colour/ learn/colour.jpg grey.png
 <img src=colour.jpg srcset="grey.jpg 2x" alt="Colour > grey" aria-label=Colour>
 <input name=colour placeholder=Colour title="Grey" id=colour-input>
 <textarea placeholder="Grey catalogue">colour</textarea>
 <span lang="de">colour <em>Grey</em></span> colour
 &ldquo;grey <em>colour</em>&rdquo; "grey colour" 'grey colour' and don't lose colour.
 <q title="colour">colour</q> <cite>grey</cite> <code>colour</code> <kbd>grey</kbd>
 <samp>grey</samp> <pre>colour</pre>
 <blockquote><p>colour</p></blockquote>
 <p>co<em>lou</em>r, col&#111;ur, and analyses.</p>
 <!-- colour > grey -->
</body></html>
'''
    expected = old.replace("COLOUR catalogue", "COLOR catalog").replace("Grey colour", "Gray color")
    expected = expected.replace("Colour licence", "Color license").replace("Colour catalogue", "Color catalog")
    expected = expected.replace(r"It is col\u006fur.", "It is color.")
    expected = expected.replace("Colour <em>catalogue", "Color <em>catalog")
    expected = expected.replace("colourful CoLoUr COLOUR Colour colour colours", "colorful CoLor COLOR Color color colors")
    expected = expected.replace(">Colour</a>", ">Color</a>").replace('alt="Colour > grey"', 'alt="Color > gray"')
    expected = expected.replace("aria-label=Colour", "aria-label=Color").replace("placeholder=Colour", "placeholder=Color")
    expected = expected.replace('title="Grey"', 'title="Gray"').replace('placeholder="Grey catalogue"', 'placeholder="Gray catalog"')
    expected = expected.replace("</em></span> colour", "</em></span> color")
    expected = expected.replace("lose colour", "lose color").replace("co<em>lou</em>r", "co<em>lo</em>r").replace("col&#111;ur", "color")
    page.write_text(old)
    (site / "colour.jpg").touch()
    (site / "llms-full.txt").write_text("Colour in ![Grey](colour.jpg). `colour` and [Colour](/colour/).\n")
    (site / "assistant.js").write_text('label.textContent = "Your licence";\n')
    (tools / "related_links.py").write_text('''import sys
from pathlib import Path

if "--check" in sys.argv:
    raise SystemExit(1)
Path("de/index.html").write_text("unexpected write")
''')
    for slug in ("frozen", "live-arm", "headline-arm", "de"):
        folder = site / slug
        folder.mkdir()
        (folder / "index.html").write_text('<title>Grey colour</title><p>Grey colour</p>\n')
    (tools / "frozen_arms.txt").write_text("/frozen/\n")
    arms = Path(env["HOME"]) / "ops" / "search" / "ARMS.md"
    registered = arms.read_bytes()
    arms.write_bytes(registered + b"\ncrispvideo.app | /live-arm/ | test\ncrispvideo.app | /headline-arm/ [title-only] | test\n")

    companion = tools / "template.py"
    companion.write_text('''colour = 1
key = "colour key"
labels = {"colour key": 1, "title": "Colour"}
match = labels[key]
filename = "colour.jpg"
url = "https://example.test/colour"
css = ".colour { color: grey; }"
before = f"Colour {labels['colour key']} outside"
dynamic = "{colour} and colour."
one = ("Someone said “" "grey colour” and showed colour.")
html = '<img src="colour.jpg" alt="Grey colour"><a href="/colour/">Colour</a>'
''')
    old_sources = hashes(site)
    try:
        _, out = run(site, env, "us_spelling.py", "--check", expected=1)
        assert hashes(site) == old_sources, "Check mode changed a fixture."
        assert "index.html:2:COLOUR" in out and "analyses |" in out
        assert "assistant.js:1:licence" in out and "index.html:9:Colour" in out, out
        assert "Notes, quoted (" in out and "Notes, report only (" in out
        _, applied = run(site, env, "us_spelling.py", "--apply", expected=0)
        assert "Left alone, check already failed (exit 1): related_links.py --check" in applied, applied
        assert "Running generator: related_links.py" not in applied, applied
        print("Stale generator: related_links.py --check exited 1 and its write mode was skipped.")
        assert page.read_text() == expected, "\n".join(page.read_text().splitlines())
        current = hashes(site)
        for slug in ("frozen", "live-arm", "de"):
            assert current[Path(slug, "index.html")] == old_sources[Path(slug, "index.html")]
        assert (site / "headline-arm/index.html").read_text() == "<title>Grey colour</title><p>Gray color</p>\n"
        assert (site / "llms-full.txt").read_text() == "Color in ![Gray](colour.jpg). `colour` and [Color](/colour/).\n"
        text = companion.read_text()
        for value in ('key = "colour key"', '"colour key": 1', '"title": "Color"', "labels['colour key']",
                      'f"Color {', '"{colour} and color."', '” and showed color.', 'src="colour.jpg" alt="Gray color"',
                      'href="/colour/">Color', 'css = ".colour { color: grey; }"'):
            assert value in text, value
        run(site, env, "us_spelling.py", "--check", expected=0)
        page.write_text(expected.replace("lose color", "lose colour"))
        run(site, env, "us_spelling.py", "--check", expected=1)

        def broken_tool(source):
            return source.replace('href="/learn/colour/"', 'href="/learn/color/"')

        assert broken_tool(old) != old
        assert protected_html(old) != protected_html(broken_tool(old)), "The protected markup check missed a bad href edit."
    finally:
        arms.write_bytes(registered)


def sale_order(folder, before, applied, env, pool=None):
    other = folder / "sale-first"
    copy_fixture(before, other)
    end = parse(json.loads((before / "_tools/december_prices.json").read_text())["sale"]["ends"])
    later = (end + timedelta(seconds=1)).isoformat()
    # Pages carry the price for the clock they were built at, so the spelling
    # tool's generators must run at an instant the tree is current for. Once
    # the cutover is past, that instant is now, not the old cutover.
    pinned = max(end + timedelta(seconds=1), sale_clock.now()).isoformat()
    start = hashes(before)
    spelled = hashes(applied)

    def cutover(site):
        runner = folder / f"sale-runner-{site.name}"
        runner.mkdir()
        copy_fixture(site / "_tools", runner / "_tools")
        shutil.copy2(site / "sale-bar.js", runner)  # offer.py reads it beside _tools
        args = ("--apply", "--site", site, "--today", later)
        return args, run(site, env, "end_sale.py", *args, runner=runner)

    order = (applied, other)
    results = map(cutover, order) if pool is None else pool.map(cutover, order)
    for args, result in results:
        require_exit("end_sale.py", args, result, 0)
    sale = hashes(other)
    touched = sum(start[p] != spelled[p] and start[p] != sale[p] for p in start)
    # Give the spelling tool's generator subprocesses the post-cutover clock
    # while checking the sale-first tree.
    clock = other / "_tools/sale_clock.py"
    original = clock.read_bytes()
    clock.write_bytes(original + f"\n_instant.set(parse({pinned!r}))\n".encode())
    try:
        run(other, env, "us_spelling.py", "--apply", expected=0)
    finally:
        clock.write_bytes(original)
    a, b = hashes(applied), hashes(other)
    assert a.keys() == b.keys()
    assert a == b, "Sale order differs in " + ", ".join(str(p) for p in a if a[p] != b[p])
    print(f"Sale order: identical bytes, {touched} files changed by both tools.")


def copied_results(before, after, env, commands, pool):
    def check_pair(command):
        return command, run(before, env, *command), run(after, env, *command)

    if pool is None:
        yield from map(check_pair, commands)
        return

    # price_sources.py plants and restores pages. Let every reader finish
    # before it writes to either copy.
    commands = list(commands)
    readers = [(index, command) for index, command in enumerate(commands)
               if command[0] != "price_sources.py"]
    readers.sort(key=lambda item: item[1][0] != "test_end_sale.py")
    pending = {index: [pool.submit(run, site, env, *command) for site in (before, after)]
               for index, command in readers}
    for index, command in enumerate(commands):
        if index in pending:
            old, new = (future.result() for future in pending[index])
            yield command, old, new
        else:
            wait([future for pair in pending.values() for future in pair])
            yield check_pair(command)


def copied_checks(before, after, env, commands=None, pool=None):
    if commands is None:
        print("page_dates.py --check uses Git history and is omitted from the copy checks.")
        tests = [(path.name,) for path in sorted((before / "_tools").glob("test_*.py")) if path.name != Path(__file__).name]
        commands = [*CHECKS, *tests]
    failures = []
    for parts, (old, message), (new, output) in copied_results(before, after, env, commands, pool):
        command = " ".join(parts)
        print(f"{command}: untouched {old}, applied {new}", flush=True)
        if old:
            lines = [line.strip() for line in message.splitlines() if line.strip()]
            errors = [line for line in lines if re.search(r"^FAIL |^STALE |Error:|^fatal:| is required", line)]
            for line in lines if len(lines) <= 5 else [*(errors or lines)[:3], lines[-1]]:
                print(f"  {line[:350]}")
        elif new:
            failures.append(command)
            print(output.rstrip())
    return failures


def require_checks(failures):
    assert not failures, "Checks regressed: " + ", ".join(failures)


def run_fail_safe(folder, before, env):
    broken = folder / "bad-generator"
    copy_fixture(before, broken)
    generator = broken / "_tools/hub_notes.py"
    generator.write_text('''import sys
from pathlib import Path

page = Path("de/index.html")
old = page.read_bytes()
if "--check" in sys.argv:
    source = Path("_tools/llms_txt.py").read_bytes()
    raise SystemExit(b"restoring and colour exports" not in source and b"Crisq Video" not in old)
updated = old.replace(b"restoring and colour exports", b"restoring and color exports", 1)
page.write_bytes(updated.replace(b"Crisp Video", b"Crisq Video", 1))
''')
    page = (broken / "de/index.html").read_bytes()
    line = page[:page.index(b"Crisp Video")].count(b"\n") + 1
    original = hashes(broken)
    result = run(broken, env, "us_spelling.py", "--apply")
    return broken, line, original, result


def fail_safe(probe):
    broken, line, original, result = probe
    require_exit("us_spelling.py", ("--apply",), result, 2)
    status, output = result
    assert "Running generator: hub_notes.py" in output, output
    assert f"de/index.html:{line}: changed beyond the word list" in output, output
    assert original == hashes(broken), "A rejected generator left a partial rewrite."
    print(f"Fail-safe: exit {status}, de/index.html:{line} named, the copy is byte-identical.", flush=True)


def run_failure_probe(folder, before, env):
    broken = folder / "no-generator-writes"
    copy_fixture(before, broken)
    tool = broken / "_tools/us_spelling.py"
    source = tool.read_text()
    # Keep the direct rewrite so the checks can see the effect of skipping the writers.
    writes = "        current = snapshot(copy)\n"
    matches = source.count(writes)
    args = ("--check-regressions", before, broken)
    if matches != 1:
        return matches, args, None, None
    tool.write_text(source.replace(writes, "        return {site / path: pair for path, pair in changes.items()}, []\n"))
    applied = run(broken, env, "us_spelling.py", "--apply")
    checked = run(broken, env, "test_us_spelling.py", *args, runner=SITE) if applied[0] == 0 else None
    return matches, args, applied, checked


def can_fail(probe):
    matches, args, applied, checked = probe
    assert matches == 1
    require_exit("us_spelling.py", ("--apply",), applied, 0)
    require_exit("test_us_spelling.py", args, checked, 1)
    status, output = checked
    expected = "Checks regressed: " + ", ".join(" ".join(command) for command in REGRESSIONS)
    assert expected in output, output
    print(f"Can-fail: exit {status}. {expected}", flush=True)


def claim_baseline(before, after, env):
    def verdicts(site):
        _, output = run(site, env, "gate_read_dates.py", "--list", expected=0)
        return Counter(line.split("“", 1)[0].strip()
                       for line in output.splitlines() if line.strip().startswith(("FAIL ", "REREAD ")))

    old, new = verdicts(before), verdicts(after)
    assert old == new, f"Claim baseline verdicts changed: added {new - old}, removed {old - new}"
    print(f"gate_read_dates.py --list: exits 0 on both copies, {sum(old.values())} undated claim verdicts agree.")


def main():
    jobs = int(os.environ.get(SPELLING_JOBS, DEFAULT_JOBS))
    if len(sys.argv) > 1 and sys.argv[1] == "--check-regressions":
        with ThreadPoolExecutor(max_workers=jobs) as workers:
            pool = workers if jobs > 1 else None
            require_checks(copied_checks(Path(sys.argv[2]), Path(sys.argv[3]), os.environ, REGRESSIONS, pool))
        return 0
    with TemporaryDirectory(prefix="crisp-us-spelling-") as directory, ThreadPoolExecutor(max_workers=jobs) as workers:
        folder = Path(directory)
        pool = workers if jobs > 1 else None
        arms = Path.home() / "ops/search/ARMS.md"
        home = folder / "home"
        (home / "ops/search").mkdir(parents=True)
        shutil.copyfile(arms, home / "ops/search/ARMS.md")
        env = {**os.environ, "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1", "CRISP_NO_COUNTS": "1",
               "CRISP_CHECK_TILL": "0"}
        fixture(folder / "fixture", env)
        before, after = folder / "before", folder / "after"
        full_copy(SITE, before)
        copy_fixture(before, after)
        engine = folder / "backend/crisp_engine/entitlement.py"
        engine.parent.mkdir(parents=True)
        engine.write_text(llms_txt.engine_source(), encoding="utf-8")
        start = hashes(before)
        needs_probe = b"restoring and colour exports" in (before / "_tools/llms_txt.py").read_bytes()
        rejected_generator = missing_writes = None
        if needs_probe and pool is not None:
            # The probes read a copy that price_sources.py never writes to.
            # Each uses one slot, leaving one for the main test's CLI calls.
            probe_before = folder / "probe-before"
            copy_fixture(before, probe_before)
            missing_writes = pool.submit(run_failure_probe, folder, probe_before, {**env, SPELLING_JOBS: "1"})
            if jobs > 2:
                rejected_generator = pool.submit(run_fail_safe, folder, probe_before, env)
        state, out = run(after, env, "us_spelling.py", "--check")
        assert state in {0, 1}, out
        if state == 1:
            assert " -> " in out
        else:
            assert "0 word changes" in out
            print("Site already uses US spelling. The fixture above exercised check mode on old copy.")
        assert hashes(after) == start, "Check mode changed the site."
        _, applied = run(after, env, "us_spelling.py", "--apply", expected=0)
        end = hashes(after)
        assert start.keys() == end.keys(), "A file name changed."
        assert {p.relative_to(before) for p in before.rglob("*") if p.is_dir()} == {
            p.relative_to(after) for p in after.rglob("*") if p.is_dir()}, "A folder name changed."
        changed = [p for p in start if start[p] != end[p]]
        protection(before, after, changed)
        words = Words(before / "_tools/us_spelling_words.json")
        translated = []
        for path in changed:
            try:
                left, right = (root.joinpath(path).read_bytes().decode() for root in (before, after))
                lines = list(spelling_lines(left, right, words))
            except ValueError as error:
                raise AssertionError(f"{path}: {error}") from error
            if path.parts[0] in LOCALES:
                translated.extend((path, *line) for line in lines)
        listing = "\n".join(f"{path}:{line}\n  Before: {old}\n  After:  {new}"
                            for path, line, old, new in sorted(translated))
        heading = f"Translated generator changes ({len(translated)})"
        for output in (out, applied):
            assert heading + "\n" in output, output
            assert ("\n" + output.split(heading + "\n", 1)[1]).split("\nUpdated ", 1)[0].strip("\n") == listing, output
        print(heading)
        if listing:
            print(listing, flush=True)
        run(after, env, "us_spelling.py", "--check", expected=0)
        _, repeated = run(after, env, "us_spelling.py", "--apply", expected=0)
        assert "Updated 0 files." in repeated and hashes(after) == end, "Applying again changed a byte."
        totals = Counter(path.suffix for path in changed)
        print(next(line for line in applied.splitlines() if line.startswith("us_spelling:")), flush=True)
        print(f"Spelling checks: {dict(totals)}, all protected bytes and file names held, repeat apply was clean.", flush=True)
        claim_baseline(before, after, env)
        failures = copied_checks(before, after, env, pool=pool)
        assert hashes(before) == start and hashes(after) == end, "A gate changed the site."
        sale_order(folder, before, after, env, pool)
        require_checks(failures)
        if needs_probe:
            fail_safe(rejected_generator.result() if rejected_generator is not None else run_fail_safe(
                folder, before, env))
            can_fail(missing_writes.result() if missing_writes is not None else run_failure_probe(
                folder, before, {**env, SPELLING_JOBS: "1"}))
    print("US spelling checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
