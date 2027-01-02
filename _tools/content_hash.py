#!/usr/bin/env python3
"""The hash of what a READER sees, so a template change cannot move a page's date.

WHY. On 2026-09-15 commit 0fdc72e ("The Outlier anatomy, applied mechanically to 111 pages")
touched 110 index.html files. `page_dates.content_changed` counted any diff line that was not a
date line as a content change, so all 110 lastmods moved to 09-15 — and IndexNow, correctly,
resent 120 URLs the next day. The live sitemap still shows 110 of 122 entries sharing one date,
which tells a crawler the site is generated rather than maintained.

Reading that commit's own diff shows what actually moved on most of those pages:

  * `datePublished` / `dateModified` added to the schema        <- a date, by definition
  * a `BreadcrumbList` JSON-LD block                            <- navigation, in schema form
  * `<div class="updated">… published … · last updated …</div>` <- the byline, a date line
  * a `<div class="quick">` wrapper promoting the existing lede <- REAL content, on 76 pages

So the honest answer was never 110. It was the pages whose article text changed.

WHAT COUNTS AS CONTENT HERE. Every page on this site has the same three landmarks — `<nav>`,
`<article>`, `<footer>` — so the split is structural rather than a list of class names that would
rot:

  INCLUDED   <title>, the `<article>` body, and JSON-LD that describes the PAGE
  EXCLUDED   <nav>, <footer>, everything else outside <article>, analytics/pixel scripts,
             generated Related navigation inside the article,
             BreadcrumbList blocks, the `<div class="updated">` byline and the JSON-LD "author" that
             restates it, and every datePublished/dateModified value wherever it appears; and JSON-LD that RESTATES the
             article: FAQPage blocks, Article "headline" and HowTo "name" (2026-10-19, below)

⚠️ SCHEMA THAT RESTATES THE PAGE IS NOT CONTENT (2026-10-19). FAQPage is now BUILT from the
visible FAQ (_tools/faq_jsonld.py) and a headline or HowTo name must EQUAL the H1
(_tools/schema_matches_page.py, a pre-push gate), so both are copies of text this hash already
reads inside <article>, exactly as BreadcrumbList is a copy of the nav. Counting them made a
schema-only fix look like an edit: rebuilding 67 FAQ blocks and 23 headlines from their pages
would have moved 44 pages' dateModified, and the "last updated" a reader sees, to that day with
nothing on the page changed. Excluded, it moves none, and the only page whose date changes is
vs/aiarty-video-enhancer-alternative-mac (2026-10-16 -> 2026-10-15): its 10-16 commit 91bebad
touched only the JSON-LD headline's stray span markup. A real FAQ or H1 edit still counts,
because the article text it restates is still hashed.

⚠️ THE DATE FIELDS MUST BE EXCLUDED OR THIS FEEDS ITSELF. Writing a date is a commit; if the date
were part of the hash, tomorrow's run would see yesterday's date-write as a content change and
walk the value forward forever with nothing ever being edited. `page_dates.py`'s docstring
records that exact loop happening twice already. This is the same rule, applied to a hash instead
of to diff lines.

⚠️ AND THE BYLINE IS INSIDE `<article>`, not in the chrome — it sits directly under the `<h1>`.
Taking "everything in the article" without removing it would reintroduce the loop through the
one element that looks most like content.
"""
from __future__ import annotations

import hashlib
import json
import re

from related_links import find_block

# The byline directly under <h1>: "Crisp · built in Grand Rapids · published X · last updated Y".
BYLINE = re.compile(r'<div class="updated">.*?</div>', re.S | re.I)
# The legal pages' own body line, "Last updated: 4 November 2026.". page_dates.py writes it with the byline since the
# 2026-11-04 audit (F16: the three legal pages' body lines said 17 Aug, 23 Aug and 1 Nov under a byline of 2026-11-04),
# so it is a date line like the byline, and hashing it would walk the date forward the same way.
BODY_UPDATED = re.compile(r'Last updated:\s*\d{1,2}\s+[A-Z][a-z]+\s+\d{4}')
# Any JSON-LD block. Kept unless it is a BreadcrumbList, which restates the nav.
LDJSON = re.compile(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
# Date values, wherever they appear and however they are spaced.
DATEFIELD = re.compile(r'"date(?:Modified|Published)"\s*:\s*"[^"]*"', re.I)
# The author, wherever a block names one. It restates the byline under the H1, which is excluded above for the same
# reason: _tools/byline.py writes the two together (2026-11-02), and counting the JSON-LD half would date-stamp 37 pages
# "last updated today" for a change no reader can see in the article.
AUTHORFIELD = re.compile(r'"author"\s*:\s*(?:\{[^{}]*\}|"[^"]*")\s*,?', re.I)
ARTICLE = re.compile(r'<article\b[^>]*>(.*?)</article>', re.S | re.I)
TITLE = re.compile(r'<title\b[^>]*>(.*?)</title>', re.S | re.I)
# The Windows installer button product_box.py puts first in each box for a Windows visitor (2026-12-22). It repeats the Windows link
# the box already carried and is hidden from everyone else, so adding it to 150 pages is not an edit of 150 articles.
WINDOWS_BUTTON = re.compile(r'<a class="btn win-btn" data-track="pbox-(?:top|end)-windows"[^>]*>[^<]*</a>\s*')
#: What a PC needs, which each of those boxes shows a PC visitor in place of the Mac's needs (Merge Desk, 2026-12-22). The generated
#: words exactly; test_windows_visitor_sees_windows_first_1222.py fails if the boxes ever say something else.
WINDOWS_NEEDS = ("Windows 10 or 11, 64-bit. AI upscaling needs graphics that support Vulkan (most PCs from 2016 on have them); "
                 "on other PCs Crisp makes a standard upscale, not AI")
WINDOWS_FINE = re.compile(r'<span class="mac-only">(Mac: (?:(?!</span>).)*)</span><span class="win-only">' + re.escape(WINDOWS_NEEDS) + '</span>')
#: The same on the pages in another language (lang_pages.py, 2026-12-23): their button, and the PC's needs beside the Mac's.
WINDOWS_BUTTON_LANG = re.compile(r'<a class="btn win-btn" data-track="(?:de|es|ja|pt-br)-[^"]*-windows"[^>]*>[^<]*</a>\s*')
WINDOWS_FINE_LANG = re.compile(r'<span class="mac-only">(macOS (?:(?!</span>).)*)</span><span class="win-only">Windows 10[^<]*</span>')
WINDOWS_LINE_LANG = re.compile(r'(<p class="windows-download">)<span class="mac-only">((?:(?!</span>).)*)</span>')
# The free upscaler guide's approved Buy annotation belongs to the purchase controls.
# Keep its editorial date tied to the comparison itself.
UPSCALER_BUY_CONTEXT = re.compile(
    r'<span[^>]*>(<a\b[^>]*data-track="pbox-(?:strip|top|end)-buy"'
    r'[^>]*href="https://crispvideo\.app/buy/crisp\?src=best-free-video-upscaler-mac-pbox-(?:strip|top|end)"'
    r'[^>]*>Buy Pro</a>) for the whole video</span>')
TAGS = re.compile(r'<[^>]+>')
#: The ?v= after a picture's name in the page's schema: it moves with the file, not with what the page says (24 December 2026).
PICTURE_NUMBER = re.compile(r'(\.(?:png|jpe?g|webp|avif))\?v=[0-9a-f]+')


def without_windows_box(html: str) -> str:
    """The page as it reads without what product_box.py puts in each box for Windows visitors only."""
    html = WINDOWS_FINE.sub(r"\1", WINDOWS_BUTTON.sub("", html))
    return WINDOWS_LINE_LANG.sub(r"\1\2", WINDOWS_FINE_LANG.sub(r"\1", WINDOWS_BUTTON_LANG.sub("", html)))


# Schema that restates the article (see the docstring): a whole FAQPage block, a headline, a HowTo's own name.
FAQ_BLOCK = re.compile(r'^\s*\{[^{]*?"@type"\s*:\s*"FAQPage"', re.S)
HEADLINE = re.compile(r'"headline"\s*:\s*"(?:[^"\\]|\\.)*"')
NAME = re.compile(r'"name"\s*:\s*"((?:[^"\\]|\\.)*)"')


def _restated_removed(block: str) -> str | None:
    """The block without what it restates from the article; None when the whole block is a restatement."""
    if FAQ_BLOCK.match(block) and '"@graph"' not in block:
        return None
    block = HEADLINE.sub('"headline":""', block)
    if '"HowTo"' in block:
        try:
            name = json.loads(block).get("name")
        except (ValueError, AttributeError):
            name = None
        for m in NAME.finditer(block) if isinstance(name, str) else ():
            if json.loads('"' + m.group(1) + '"') == name:     # the HowTo's own name, not a step's
                block = block[:m.start()] + '"name":""' + block[m.end():]
                break
    return block


def content_of(html: str) -> str:
    """The reader-visible substance of a page, normalised. Chrome removed, dates removed."""
    import offer
    html = PICTURE_NUMBER.sub(r"\1", offer.mask(html))
    parts: list[str] = []

    m = TITLE.search(html)
    if m:
        parts.append(TAGS.sub(" ", m.group(1)))

    for block in LDJSON.findall(html):
        if '"BreadcrumbList"' in block or "'BreadcrumbList'" in block:
            continue                      # navigation restated as schema; not page content
        block = _restated_removed(block)
        if block is None:
            continue                      # the visible FAQ restated as schema; the article text counts
        parts.append(AUTHORFIELD.sub("", DATEFIELD.sub("", block)))

    body = ARTICLE.search(html)
    if body:
        text = body.group(1)
        related = find_block(html)
        if related:
            text = html[body.start(1):related.start()] + html[related.end():body.end(1)]
        text = UPSCALER_BUY_CONTEXT.sub(r"\1", text)
        text = BODY_UPDATED.sub(" ", BYLINE.sub(" ", without_windows_box(text)))     # the byline is INSIDE the article
        parts.append(TAGS.sub(" ", text))

    return re.sub(r"\s+", " ", " ".join(parts)).strip()


def hash_of(html: str) -> str:
    return hashlib.sha256(content_of(html).encode("utf-8")).hexdigest()[:16]
