#!/usr/bin/env python3
"""Check Crisp's own Buy and Download routes and their click tracking."""

from collections import Counter
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import parse_qs, urlsplit


SITE = Path(__file__).resolve().parents[1]
BASE = "adb13450"
HUB = "https://kerr-affiliate-hub.kerrco.workers.dev"
ORIGIN = "https://crispvideo.app"
BUY = "/buy/crisp"
DOWNLOAD = "/dl/crisp"
INSTALLER = re.compile(r"(?:Crisp\.dmg|Crisp-\d+(?:\.\d+)*-x64-setup\.exe)$")


class Links(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.hrefs = []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.hrefs.extend(value for name, value in attrs if name == "href" and value)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=SITE, encoding="utf-8")


def route_links(hrefs, origin, route):
    return [href for href in hrefs if href.startswith(origin + route) and urlsplit(href).path == route]


def sources(href):
    return parse_qs(urlsplit(href).query).get("src", [])


def check_tracking(track):
    selector = """document.querySelector('a[href*="//crispvideo.app/buy/crisp"]')"""
    if selector not in track:
        raise SystemExit("track.js: Unlock Pro uses the wrong checkout selector")

    probes = [
        (ORIGIN + BUY + "?src=probe", "Buy"),
        (HUB + "/buy/bundle?src=probe", "Buy"),
        ("https://checkout.dodopayments.com/buy/probe", "Buy"),
        (ORIGIN + DOWNLOAD + "?src=probe&to=https://example.test/Crisp.dmg", "Download"),
        (ORIGIN + DOWNLOAD + "?src=probe&to=https://example.test/Crisp-1.2.3-x64-setup.exe", "Download"),
    ]
    setup = """
const assert = require('node:assert/strict');
const clicks = [];
const events = [];
const window = {plausible: event => events.push(event), addEventListener: (event, fn) => { if (event === 'click') clicks.push(fn); }};
const document = {
  documentElement: {lang: 'en', classList: {contains: () => true}},
  addEventListener: () => {},
};
"""
    check = """
for (const [href, expected] of probes) {
  events.length = 0;
  const anchor = {getAttribute: name => ({href, 'data-track': 'probe'})[name]};
  clicks[0]({type: 'click', button: 0, defaultPrevented: false, target: {closest: () => anchor}, metaKey: true});
  assert.deepEqual(events, [expected], href);
}
"""
    subprocess.run(["node", "-"], input=setup + track + "\nconst probes = " + json.dumps(probes) + ";\n" + check,
                   text=True, check=True)


def main():
    pages = {}
    leftovers = []
    for path in sorted(SITE.rglob("*")):
        rel = path.relative_to(SITE)
        if rel.parts[0] == ".git" or "node_modules" in rel.parts:
            continue
        if path.suffix not in {".html", ".js"} and not (rel.parent == Path("_tools") and path.suffix == ".py"):
            continue
        if not path.is_file():
            continue
        source = path.read_text(encoding="utf-8")
        if any(HUB.split("//", 1)[1] + route in source for route in (BUY, DOWNLOAD)):
            leftovers.append(rel.as_posix())
        if path.suffix == ".html":
            pages[rel.as_posix()] = Links(source).hrefs
    if leftovers:
        raise SystemExit(f"{len(leftovers)} files still name the Crisp hub routes. First five: {', '.join(leftovers[:5])}")

    hrefs = [href for links in pages.values() for href in links]
    buys = route_links(hrefs, ORIGIN, BUY)
    downloads = route_links(hrefs, ORIGIN, DOWNLOAD)
    for href in buys + downloads:
        if not sources(href):
            raise SystemExit(f"Missing src value in {href}")
    for href in downloads:
        if not INSTALLER.search(href):
            raise SystemExit(f"Missing installer ending in {href}")
    if not downloads:
        raise SystemExit("No Crisp installer links found")

    old_home = Links(git("show", f"{BASE}:index.html")).hrefs
    old_src = {src for href in route_links(old_home, HUB, BUY) for src in sources(href)}
    new_src = {src for href in route_links(pages["index.html"], ORIGIN, BUY) for src in sources(href)}
    # CEO, 30 December: restore the two 2 December links with their original src,
    # alongside the current first-screen Buy button.
    expected_src = old_src | {"home-hero-btn"}
    if not old_src or expected_src != new_src:
        raise SystemExit(f"Home Buy src values changed from {sorted(expected_src)} to {sorted(new_src)}")

    other_routes = ("/buy/bundle", "/buy/docket", "/buy/outlier")
    patterns = [arg for route in other_routes for arg in ("-e", HUB + route)]
    old_files = git("grep", "-l", "-F", *patterns, BASE, "--", "*.html").splitlines()
    old_hrefs = [href for name in old_files for href in Links(git("show", name)).hrefs]
    for route in other_routes:
        old = Counter(route_links(old_hrefs, HUB, route))
        new = Counter(route_links(hrefs, HUB, route))
        if not old or old != new:
            raise SystemExit(f"Hub links for {route} changed from {dict(old)} to {dict(new)}")

    check_tracking((SITE / "track.js").read_text(encoding="utf-8"))
    print(f"Checked {len(buys)} Crisp Buy links and {len(downloads)} Crisp installer links.")


if __name__ == "__main__":
    main()
