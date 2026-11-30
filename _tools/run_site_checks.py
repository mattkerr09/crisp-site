#!/usr/bin/env python3
"""Run the site's offline checks and report unexpected results."""
import argparse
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
)


def discover():
    commands = []
    for script in sorted(TOOLS.iterdir()):
        if (script.is_file() and script.suffix == ".py"
                and script.name.startswith(("test_", "gate_"))):
            commands.extend((script.name, *args) for args in GATE_ARGS.get(script.name, ((),)))
    return commands + list(EXTRA_CHECKS)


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
        if (SITE / "latest.json").is_file():
            paths.append(SITE / "latest.json")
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
    result = (run_price_sources(command, environment) if command[0] == "price_sources.py"
              else run_process(command, SITE, environment))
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
    row = dict(check=name, exit_code=result.returncode, seconds=round(seconds, 3),
               last_line=last_line, status=status)
    print(f"{result.returncode:>3} {seconds:7.2f}s  {name}  [{status}]  {last_line}", flush=True)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="list checks without running them")
    parser.add_argument("--json", type=Path, metavar="PATH", help="save the table outside the site tree")
    args = parser.parse_args()
    if args.list and args.json is not None:
        parser.error("--list does not write JSON")
    if args.json is not None and args.json.resolve().is_relative_to(SITE):
        parser.error("--json must point outside the site tree")

    commands = discover()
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
    for override in ("CRISP_CHECK_TILL", "CRISP_ALLOW_STALE_READS", "SITE_TODAY"):
        environment.pop(override, None)
    rows = [run_check(command, known.get(" ".join(command)), environment) for command in commands]
    orphans = sorted(known.keys() - {row["check"] for row in rows})
    for name in orphans:
        print(f"ERROR: known-red entry matches no check: {name}")
    if args.json is not None:
        try:
            args.json.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
        except OSError as error:
            print(f"ERROR: could not write the JSON table: {error}", file=sys.stderr)
            return 1
    return int(bool(orphans) or any(row["status"].startswith("ERROR") for row in rows))


if __name__ == "__main__":
    sys.exit(main())
