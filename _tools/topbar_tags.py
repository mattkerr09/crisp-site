#!/usr/bin/env python3
"""Every page with a menu carries the fixed top bar: Download, Buy and today's price (topbar.js, topbar.css).

    python3 _tools/topbar_tags.py          # stamp the pages
    python3 _tools/topbar_tags.py --check  # exit 1 and name the pages whose tags are missing or old

sitewide_chrome.apply() stamps the same tags, so a page that is built again keeps its bar. The thank-you page and 404.html
carry none, and neither does a page without a menu or a page that only forwards."""
from __future__ import annotations

import hashlib
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parents[1]
TAGS = re.compile(r'<link [^>]*data-topbar>\r?\n|<script [^>]*data-topbar[^>]*></script>\r?\n')
MENU = re.compile(r'<body[^>]*>(?:(?!<main|<h1).)*?<(header|nav)\b', re.S)
#: The sale bar's own block (the room it keeps, then its script) stays the last thing in the head, as sitewide_chrome checks.
SALE = re.compile(r'<style data-kc-sale-space>|<script\b[^>]*src="[^"]*sale-bar\.js')
WITHOUT = re.compile(r'(thank-you|thankyou|thanks|404)(\.html|/|$)')
OUTSIDE = {"_tools", ".git", ".githooks", "node_modules"}


def stamp_of(name: str) -> str:
    return hashlib.sha256((SITE / name).read_bytes()).hexdigest()[:12]


def block() -> str:
    return (f'<link rel="stylesheet" href="/topbar.css?v={stamp_of("topbar.css")}" data-topbar>\n'
            f'<script src="/topbar.js?v={stamp_of("topbar.js")}" defer data-topbar></script>\n')


def stamp(source: str, relative: str) -> str:
    source = TAGS.sub("", source)
    end = source.find("</head>")
    if end < 0 or WITHOUT.match(relative) or 'http-equiv="refresh"' in source[:end] or not MENU.search(source):
        return source
    sale = SALE.search(source)
    at = sale.start() if sale and sale.start() < end else end
    return source[:at] + block() + source[at:]


def pages() -> list[Path]:
    return [p for p in sorted(SITE.rglob("*.html")) if not OUTSIDE & set(p.relative_to(SITE).parts)]


def stale() -> list[tuple[Path, str]]:
    out = []
    for page in pages():
        source = page.read_bytes().decode("utf-8")
        wanted = stamp(source, page.relative_to(SITE).as_posix())
        if wanted != source:
            out.append((page, wanted))
    return out


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--check"]):
        sys.exit(__doc__)
    old = stale()
    if sys.argv[1:]:
        print("\n".join(str(p.relative_to(SITE)) for p, _ in old) or "top bar: every page with a menu has it")
        sys.exit(bool(old))
    for page, wanted in old:
        page.write_bytes(wanted.encode("utf-8"))
    print(f"top bar: {len(old)} pages written")
