#!/usr/bin/env python3
"""Give every learn article links to its neighbours, so no page is reachable only from the hub.

WHY. Before this, one of the twenty learn articles carried a Related block. The rest linked
onward only where the prose happened to mention another page, so most were reachable from the
/learn/ hub and nowhere else. A page with one route in is a page a crawler reaches last and a
reader leaves from.

Each generated list takes the next three eligible pages in its section's alphabetical order,
wrapping at the end. Lists stay in place and keep required links. Pages with editorial lists,
reviewed copy or no safe place to insert a list have a reason in related_keep.json.

    python3 _tools/related_links.py           # write
    python3 _tools/related_links.py --check   # exit 1 if any page's block is stale
"""
from __future__ import annotations

from functools import lru_cache
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

if __name__ == "__main__":
    sys.dont_write_bytecode = True

from faq_jsonld import ARTICLE, HEADING, HIDDEN, is_question, text_of, visible_faq

SITE = Path(__file__).resolve().parent.parent
#: Every section whose pages should link to their neighbours. Each links WITHIN itself: a
#: comparison page's useful neighbour is another comparison, not a how-to.
SECTIONS = ("learn", "vs", "best", "how-to", "for")
N = 3
# Preferred insertion point for a new list, just above the download button.
CTA = '  <p><a class="btn" href="https://crispvideo.app/#download">Download Crisp for Mac</a>'
# Fallback for pages without that button.
END = "</div></article>"
STUB = re.compile(r'<meta\s+http-equiv="refresh"\s+content="0;\s*url=', re.I)
# The list owns its trailing blank line.
BLOCK = re.compile(r"  <h2>Related</h2>\n  <ul>\n(?:    <li>.*?</li>\n)+  </ul>\n\n")
CANONICAL = re.compile(r'<link rel="canonical" href="https://crispvideo\.app/([^"]*)"')
ROW = re.compile(r"^    <li>.*?</li>$", re.M)
LINK = re.compile(r"""<a\b[^>]*?\s+href=(["'])(.*?)\1""", re.I)
GENERATED_LINK = re.compile(r'^    <li><a href="([^"]+)">(.*?)</a></li>$', re.M)
EDITORIAL_LINK = re.compile(r'<p\b[^>]*>\s*(?:<strong>)?(?:Related|See also):', re.I)
DETAILS = re.compile(r'<details\b[^>]*>\s*<summary\b[^>]*>(.*?)</summary>', re.S | re.I)

# test_best_compared_1120.py loads review history at import through test_measured_answers.
BEST_COMPARED_PAGES = {
    "best/index.html",
    "best/ai-video-enhancer-mac/index.html",
    "best/free-video-upscaler-mac/index.html",
    "best/image-upscaler-mac/index.html",
    "best/photo-enhancer-mac/index.html",
    "best/video-compressor-for-mac/index.html",
    "best/video-converter-for-mac/index.html",
}
BEST_BANNED = re.compile(
    r'(?i:\b(?:best|top|winner|honest|unbiased|independent)\b|#1|our pick)'
    r'|[\u2013\u2014()]|\b(?:gate|Codex|job|Article Studio)\b'
    r'|\b\d{4}-\d\d-\d\d(?:T\S+)?\b|\b\S+\.(?:py|html|md)\b')


@lru_cache(maxsize=1)
def keep_config() -> dict:
    return json.loads((SITE / "_tools" / "related_keep.json").read_text(encoding="utf-8"))


def find_block(source: str, page: str | None = None) -> re.Match | None:
    """Find the writer's list inside the article, including in a Git snapshot."""
    if page is None:
        canonical = CANONICAL.search(source)
        if canonical:
            page = canonical[1].removesuffix("/") + "/index.html"
    if page is not None and (page.split("/")[0] not in SECTIONS or page.count("/") != 2):
        return None
    # These editorial lists use the generator's old markup. Keep their text in
    # the hash, including in older snapshots where ownership is ambiguous.
    if page in keep_config()["hand_written_blocks"]:
        return None
    article = ARTICLE.search(source)
    if article:
        return BLOCK.search(source, article.start(1), article.end(1))
    return None


def articles(section: Path) -> list[tuple[str, str, Path]]:
    """(slug, title, path) for every article in the section, in a stable order."""
    out = []
    for d in sorted(p for p in section.iterdir() if p.is_dir()):
        page = d / "index.html"
        if not page.is_file():
            continue
        text = page.read_text()
        # A redirect stub (an instant meta refresh: how a merged page forwards, since GitHub Pages cannot send a 301) is
        # not an article. Offered as a neighbour it put "This page has moved" in a Related list, which the site-vs-engine
        # stub test then blocks (2026-11-09). Same pattern as tests/_sitehtml.py _STUB.
        if STUB.search(text):
            continue
        m = re.search(r"<h1>(.*?)</h1>", text, re.S)
        if not m:
            continue
        out.append((d.name, re.sub(r"<[^>]+>", "", m.group(1)).strip(), page))
    return out


def hand_written_section(body: str) -> bool:
    return bool(EDITORIAL_LINK.search(body) or any(
        re.match(r"^(?:Related|See also|Further reading)\b", text_of(h[2]), re.I)
        for h in HEADING.finditer(body)))


def faq_before(body: str, offset: int) -> bool:
    """Check whether the proposed slot is in or after a question section."""
    body = HIDDEN.sub(lambda m: " " * len(m[0]), body)
    if any(is_question(text_of(m[1])) for m in DETAILS.finditer(body) if m.start() < offset):
        return True
    for h in HEADING.finditer(body):
        heading = text_of(h[2])
        level = h[1].lower()
        if level in ("h1", "h2"):
            if h.start() >= offset:
                break
            if re.search(r"\b(?:FAQ|frequently asked questions|questions people ask)\b", heading, re.I):
                return True
        elif level in ("h3", "h4") and is_question(heading):
            return True
    return False


def insertion_point(source: str, article: re.Match) -> int | None:
    at = source.find(CTA, article.start(1), article.end(1))
    if at < 0 and source.startswith(END, article.end(1) - len("</div>")):
        at = article.end(1) - len("</div>")
    if at >= 0 and not faq_before(article[1], at - article.start(1)):
        return at
    return None


def required_rows(block: str, required: list[str]) -> tuple[list[str], set[str]]:
    lines, reserved = [], set()
    for row in ROW.findall(block):
        hrefs = {href for _, href in LINK.findall(row)}
        routes = {url.path.rstrip("/") for url in map(urlsplit, hrefs)
                  if url.netloc in ("", "crispvideo.app")}
        if hrefs.intersection(required) or any(path.startswith("/vs/switch-from-") for path in routes):
            lines.append(row)
            reserved.update(routes)
    return lines, reserved


def label_allowed(page: str, label: str) -> bool:
    from test_up_to_4k import violations

    return not (violations(page, label) or
                (page in BEST_COMPARED_PAGES and BEST_BANNED.search(text_of(label))))


def block_for(section: str, items: list[tuple[str, str, Path]], i: int,
              page: str, block: str, required: list[str]) -> str:
    lines, reserved = required_rows(block, required)
    existing_labels = dict(GENERATED_LINK.findall(block))
    for k in range(1, len(items)):
        if len(lines) >= N:
            break
        slug, title, _ = items[(i + k) % len(items)]
        if f"/{section}/{slug}" in reserved:
            continue
        href = f"https://crispvideo.app/{section}/{slug}/"
        label = existing_labels.get(href, title)
        if not label_allowed(page, label):
            # Dropping this row would let the new title through on the next run.
            if label != title and label_allowed(page, title):
                raise ValueError(f"{page}: existing label {label!r} needs review")
            print(f"  {page}: skipped label {label!r}")
            continue
        lines.append(f'    <li><a href="{href}">{label}</a></li>')
    if not lines:
        return ""
    return "  <h2>Related</h2>\n  <ul>\n" + "\n".join(lines) + "\n  </ul>\n\n"


def rewrite(source: str, name: str, items: list[tuple[str, str, Path]], i: int,
            page: str, config: dict) -> tuple[str, str]:
    article = ARTICLE.search(source)
    if not article:
        return source, "no safe place"
    block = find_block(source, page)
    if block:
        start, end = block.span()
        other = source[article.start(1):start] + source[end:article.end(1)]
    else:
        other = article[1]
    if hand_written_section(other):
        return source, "hand-written related section"
    if not block:
        start = end = insertion_point(source, article)
        if start is None:
            return source, "no safe place"
    want = block_for(name, items, i, page, block[0] if block else "",
                     config["keep_links"].get(page, []))
    out = source[:start] + want + source[end:]
    if visible_faq(out) != visible_faq(source):
        return source, "no safe place"
    return out, ""


def main() -> int:
    from _writer_args import flags

    check = flags("--check").check
    config = keep_config()
    updates = {}
    missing_reasons = []
    total = 0
    for name in SECTIONS:
        section = SITE / name
        if not section.is_dir():
            continue
        items = articles(section)
        if len(items) < N + 1:
            print(f"  {name}: only {len(items)} pages. Need more than {N} for neighbors.")
            continue
        total += len(items)
        for i, (_, _, page) in enumerate(items):
            relative = page.relative_to(SITE).as_posix()
            if relative in config["keep_pages"]:
                continue
            source = page.read_bytes().decode("utf-8")
            out, reason = rewrite(source, name, items, i, relative, config)
            if reason:
                missing_reasons.append(f"{relative}: {reason}")
            elif out != source:
                updates[page] = out
    if missing_reasons:
        print("Add these pages and reasons to related_keep.json:")
        print("\n".join(missing_reasons))
        return 1
    if check:
        if updates:
            stale = [page.parent.relative_to(SITE).as_posix() for page in updates]
            print(f"Related block is stale on {len(stale)} pages: {', '.join(stale[:12])}"
                  + (" …" if len(stale) > 12 else ""))
            return 1
        print(f"Related block is current on all {total} pages")
        return 0
    for page, out in updates.items():
        page.write_bytes(out.encode("utf-8"))
    print(f"{len(updates)} of {total} pages updated")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
