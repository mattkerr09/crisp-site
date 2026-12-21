#!/usr/bin/env python3
"""An hreflang may only name a page a search engine may index, and every page it names must name this one back.

RULES 112. Commit 178c6f8d (17 December 2026) took the hreflang tags off the hidden door pages; 93ec7794 (20 December) brought them
back and nothing failed, so the site audit found dozens of tags pointing at noindex pages. This holds the rule on every page:

  * a page that is noindex carries no hreflang;
  * every hreflang target is a page of this site, is not noindex, and the address named is that page's own canonical address;
  * every page named returns the link (a page with a set names itself too);
  * /pricing/ and /download/ are not noindex and are in the sitemap once.

    python3 _tools/test_hreflang_only_names_open_pages.py [SITE]     (SITE defaults to this checkout)
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

ORIGIN = "https://crispvideo.app/"
SKIP_DIRS = {"_tools", ".git", "node_modules", "vendor"}
OPEN_DOORS = ("pricing/", "download/")


class Head(HTMLParser):
    def __init__(self, source: str):
        super().__init__()
        self.alternates: list[str] = []
        self.canonical = None
        self.noindex = False
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "link" and "hreflang" in a:
            self.alternates.append(a.get("href", ""))
        elif tag == "link" and a.get("rel", "").lower() == "canonical":
            self.canonical = a.get("href")
        elif tag == "meta" and a.get("name", "").lower() in ("robots", "googlebot", "bingbot"):
            self.noindex = self.noindex or "noindex" in a.get("content", "").lower()


def address(rel: str) -> str:
    return ORIGIN + (rel[: -len("index.html")] if rel == "index.html" or rel.endswith("/index.html") else rel)


def problems(site: Path) -> list[str]:
    pages = {}
    for path in sorted(site.rglob("*.html")):
        rel = path.relative_to(site)
        if not SKIP_DIRS & set(rel.parts):
            pages[address(rel.as_posix())] = Head(path.read_text(encoding="utf-8"))
    out = []
    for url, page in pages.items():
        if not page.alternates:
            continue
        if page.noindex:
            out.append(f"{url} is noindex and carries hreflang")
            continue
        own = page.canonical or url
        if own not in page.alternates:
            out.append(f"{url} has an hreflang set that does not name the page itself")
        for href in sorted(set(page.alternates)):
            target = pages.get(href)
            if target is None:
                out.append(f"{url} names {href}, which is not a page of this site")
                continue
            if target.noindex:
                out.append(f"{url} names {href}, which is noindex")
            if target.canonical != href:
                out.append(f"{url} names {href}, whose canonical address is {target.canonical}")
            if own not in target.alternates:
                out.append(f"{url} names {href}, which does not name it back")
    listed = [node.text for node in ET.parse(site / "sitemap.xml").iterfind(".//{*}loc")]
    for door in OPEN_DOORS:
        url = ORIGIN + door
        if url not in pages:
            out.append(f"{url} is missing")
        elif pages[url].noindex:
            out.append(f"{url} is noindex")
        if listed.count(url) != 1:
            out.append(f"{url} is in the sitemap {listed.count(url)} times, not once")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site", nargs="?", type=Path, default=Path(__file__).resolve().parent.parent)
    found = problems(parser.parse_args(argv).site.resolve())
    for line in found[:40]:
        print(line)
    print(f"hreflang: {len(found)} problem(s)" if found else "hreflang names only open pages, each returned; both doors are listed")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
