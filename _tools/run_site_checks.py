#!/usr/bin/env python3
"""Run the site's offline checks and report unexpected results."""
import argparse
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import date
import json
import os
from pathlib import Path
import re
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

TOOLS = Path(__file__).resolve().parent
SITE = TOOLS.parent
LANGUAGES = ("es", "ja", "pt-br")
DEFAULT_JOBS = min(4, os.cpu_count() or 1)
SPELLING_JOBS = "CRISP_SPELLING_JOBS"
SPELLING_CHECK = ("test_us_spelling.py",)
START_FIRST = (SPELLING_CHECK, ("test_end_sale.py",), ("page_dates.py", "--check"),
               ("sitemap_dates.py", "--check"), ("test_head_terms_1.py",))
GATE_ARGS = {
    # gate_de.py checks German. The generic gate needs a locale argument.
    "gate_lang.py": tuple((lang,) for lang in LANGUAGES),
}
EXTRA_CHECKS = (
    ("llms_txt.py", "--check"),
    ("hub_notes.py", "--check"),
    ("landing_pages.py", "--check"),
    ("de_pages.py", "--check"),
    *(("lang_pages.py", lang, "--home-only", "--check") for lang in LANGUAGES),
    ("product_box.py", "--check"),
    ("sitewide_chrome.py", "--check"),
    ("faq_jsonld.py", "--check"),
    ("related_links.py", "--check"),
    ("page_dates.py", "--check"),
    ("sitemap_dates.py", "--check"),
    ("schema_matches_page.py", "--check"),
    ("no_em_dash.py", "--check"),
    ("shipped_comments.py", "--check"),
    ("price_sources.py",),
    ("gate_one_price.py", "--selftest"),
    ("stage_public.py", "--selftest"),
)


def discover():
    commands = []
    for script in sorted(TOOLS.iterdir()):
        if (script.is_file() and script.suffix == ".py"
                and script.name.startswith(("test_", "gate_"))):
            commands.extend((script.name, *args) for args in GATE_ARGS.get(script.name, ((),)))
    return commands + list(EXTRA_CHECKS)


# What guards the price, the sale and the way to the checkout. Chosen by name, so a new test is in it the day it is written.
MONEY_WORDS = ("price", "buy", "sale", "offer", "astra", "assistant", "track_js", "product_box", "landing", "fit_to_size", "thank",
               "windows_visitor", "installer", "push_refs", "stage_public", "pages_publish", "fifty_off", "lang")
MONEY_MUST = ("gate_one_price.py", "price_sources.py", "product_box.py", "landing_pages.py", "test_sale_mark_on_buy.py",
              "test_buy_opens_at_once_1222.py", "test_assistant_price_refresh.py", "test_track_js_tag_is_stamped.py", "test_astra_1143.py")


def money():
    """The hook runs test_end_sale.py by itself; it takes three minutes."""
    chosen = [command for command in discover() if any(word in command[0] for word in MONEY_WORDS) and command[0] != "test_end_sale.py"]
    missing = sorted(set(MONEY_MUST) - {command[0] for command in chosen})
    if missing:
        raise SystemExit("ERROR: a check that guards the price or Buy is gone: " + ", ".join(missing))
    return chosen


def load_known_red():
    rows = json.loads((TOOLS / "site_known_red.json").read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError("known-red file must contain a list")
    known = {}
    fields = ("check", "reason", "owner", "since", "expect")
    for row in rows:
        if not isinstance(row, dict) or any(
                not isinstance(row.get(key), str) or not row[key].strip() for key in fields):
            raise ValueError("each known-red entry needs nonempty check, reason, owner, since and expect")
        date.fromisoformat(row["since"])
        name = row["check"]
        if name in known:
            raise ValueError(f"duplicate known-red entry: {name}")
        additional = row.get("also_expect", [])
        if not isinstance(additional, list) or any(
                not isinstance(fragment, str) or not fragment.strip() for fragment in additional):
            raise ValueError(f"also_expect must list nonempty text fragments: {name}")
        known[name] = (row["expect"], *additional)
    return known


def matches_expected_failure(output, expected):
    # A unittest run can report several broken assertions in one process. An
    # expected failure in one case must not excuse a different case.
    failures = re.split(r"(?m)^={70}\r?\n(?:FAIL|ERROR): ", output)[1:]
    return all(fragment in output for fragment in expected) and all(
        any(fragment in failure for fragment in expected) for failure in failures)


def run_process(command, site, environment):
    return subprocess.run(
        [sys.executable, "-B", str(site / "_tools" / command[0]), *command[1:]],
        cwd=site, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, errors="replace", env=environment,
    )


def run_price_sources(command, environment):
    # The default command plants prices in real pages for its self-checks.
    # Give it copies of the pages and the local price facts it normally reads.
    with TemporaryDirectory(prefix="crisp-price-sources-") as directory:
        folder = Path(directory)
        site = folder / "site"
        paths = [p for p in SITE.rglob("index.html")
                 if not any(part.startswith(".") for part in p.relative_to(SITE).parts)]
        paths.extend(TOOLS.glob("*.py"))
        paths.extend(TOOLS.glob("*.json"))
        for name in ("latest.json", "sale-bar.js"):
            if (SITE / name).is_file():
                paths.append(SITE / name)
        for source in paths:
            target = site / source.relative_to(SITE)
            target.parent.mkdir(parents=True, exist_ok=True)
            copyfile(source, target)

        engine_path = Path("backend/crisp_engine/entitlement.py")
        engine = SITE.parent / engine_path
        if engine.is_file():
            copied_engine = folder / engine_path
            copied_engine.parent.mkdir(parents=True)
            copyfile(engine, copied_engine)
        elif (SITE / ".git").is_file():
            # Preserve the worktree fact reader's link to the main checkout.
            gitdir = (SITE / (SITE / ".git").read_text().strip().removeprefix("gitdir: ")).resolve()
            (site / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
        return run_process(command, site, environment)


def run_check(command, expected, environment):
    name = " ".join(command)
    start = monotonic()
    try:
        result = (run_price_sources(command, environment) if command[0] == "price_sources.py"
                  else run_process(command, SITE, environment))
    except Exception as error:
        return dict(check=name, exit_code=1, seconds=monotonic() - start,
                    last_line=f"{type(error).__name__}: {error}", status="ERROR: worker failed")
    seconds = monotonic() - start
    lines = result.stdout.rstrip().splitlines()
    last_line = lines[-1].strip() if lines else ""
    if result.returncode == 0:
        status = "PASS" if expected is None else "ERROR: passed, remove it from the list"
    elif expected is None:
        status = "ERROR: unlisted failure"
    elif result.returncode > 0 and matches_expected_failure(result.stdout, expected):
        status = "KNOWN RED"
    else:
        fragments = ", ".join(repr(fragment) for fragment in expected)
        status = f"ERROR: expected {fragments}"
    return dict(check=name, exit_code=result.returncode, seconds=seconds,
                last_line=last_line, status=status)


def check_rows(commands, known, environment, jobs):
    spelling_jobs = max(1, min(DEFAULT_JOBS, jobs - 1))
    spelling_env = {**environment, SPELLING_JOBS: str(spelling_jobs)}

    def check(command):
        env = spelling_env if command == SPELLING_CHECK else environment
        return run_check(command, known.get(" ".join(command)), env)

    if jobs == 1:
        yield from map(check, commands)
        return

    # Start the longest checks first. Count the spelling test's workers on
    # its fixture copies against the same limit.
    priority = {command: index for index, command in enumerate(START_FIRST)}
    waiting = deque(sorted(enumerate(commands), key=lambda item: priority.get(item[1], len(priority))))
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        running, ready = {}, {}
        available, next_row = jobs, 0
        while waiting or running:
            while waiting:
                index, command = waiting[0]
                slots = spelling_jobs if command == SPELLING_CHECK else 1
                if slots > available:
                    break
                waiting.popleft()
                running[pool.submit(check, command)] = index, slots
                available -= slots
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                index, slots = running.pop(future)
                ready[index] = future.result()
                available += slots
            while next_row in ready:
                yield ready.pop(next_row)
                next_row += 1


def main():
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="list checks without running them")
    parser.add_argument("--money", action="store_true", help="only the checks that guard prices, sales and Buy")
    parser.add_argument("--json", type=Path, metavar="PATH", help="save the table outside the site tree")
    parser.add_argument("--jobs", type=int, default=DEFAULT_JOBS, metavar="N",
                        help="run up to N checks at once (default: %(default)s)")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.list and args.json is not None:
        parser.error("--list does not write JSON")
    if args.json is not None and args.json.resolve().is_relative_to(SITE):
        parser.error("--json must point outside the site tree")

    commands = money() if args.money else discover()
    if args.list:
        for command in commands:
            print(" ".join(command))
        return 0
    try:
        known = load_known_red()
    except (OSError, ValueError) as error:
        print(f"ERROR: site_known_red.json: {error}", file=sys.stderr)
        return 1

    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", GIT_OPTIONAL_LOCKS="0")
    for override in ("CRISP_CHECK_TILL", "CRISP_ALLOW_STALE_READS", "SITE_TODAY",
                     "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_PREFIX"):
        environment.pop(override, None)
    rows = []
    for row in check_rows(commands, known, environment, args.jobs):
        print("{exit_code:>3} {seconds:7.2f}s  {check}  [{status}]  {last_line}".format(**row), flush=True)
        row["seconds"] = round(row["seconds"], 3)
        rows.append(row)
    orphans = sorted(known.keys() - {" ".join(command) for command in discover()})
    for name in orphans:
        print(f"ERROR: known-red entry matches no check: {name}")
    failed = bool(orphans) or any(row["status"].startswith("ERROR") for row in rows)
    if args.json is not None:
        try:
            args.json.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        except OSError as error:
            print(f"ERROR: could not write the JSON table: {error}", file=sys.stderr)
            failed = True
    print(f"Total wall time: {monotonic() - start:.2f}s", flush=True)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
