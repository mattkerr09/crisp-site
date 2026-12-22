#!/usr/bin/env python3
"""RULES 112 (2026-12-17): the on-page and markup fixes the site audit asked for, written once and safe to run again.

What it does to every .html page under the site folder (a page that already has the fix is left alone):
  main     one <main> landmark: around the <article> on article pages; between the top navigation and the footer on the others
  tables   a data table with no name gets an aria-label taken from the heading just before it
  links    links that share the same words but lead to different places (the paired top and end Buy and Download links, and
           the same buttons in the home page's sections) get an aria-label that keeps the visible words and adds where the link is
  forms    the two home page forms that ask for an email use POST, never GET
  about    the Organization on /about/ is "Crisp Video" with the LLC as its legalName, and its SoftwareApplication has a category
  titles   six titles that were too short, with the same words in og:title and twitter:title
  social   every indexable door (/pricing/ and the download pages in en, de, es, ja, pt-br) gets og:url, og:image and og:description like every other indexable page

Usage:  python3 _tools/site_score_fixes.py [--check]      (--check changes nothing and exits 1 if any page would change)
"""
from __future__ import annotations

import html
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

SITE = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"_tools", ".git", "node_modules", "vendor"}

WHERE = {
    "en": {"top": "top of the page", "end": "end of the page", "strip": "start of the page", "hero": "main section", "pricing": "pricing section",
           "download": "download section", "final": "end of the page", "buy": "price card", "cta": "call to action"},
    "es": {"top": "principio de la página", "end": "final de la página"},
    "pt-BR": {"top": "topo da página", "end": "fim da página"},
    "de": {"top": "oben auf der Seite", "end": "am Ende der Seite"},
    "ja": {"top": "ページ上部", "end": "ページ末尾"},
}

TITLES = {
    "legal/privacy/index.html": ("Privacy Policy | Crisp", "Privacy Policy | Crisp Video for Mac and Windows"),
    "legal/terms/index.html": ("Terms of Use | Crisp", "Terms of Use | Crisp Video for Mac and Windows"),
    "legal/refunds/index.html": ("Refund Policy | Crisp", "Refund Policy | Crisp Video: 30-day refund"),
    "learn/what-is-png/index.html": ("What is a PNG file?", "What is a PNG file? The lossless image format explained"),
    "learn/what-is-heic/index.html": ("What is a HEIC file?", "What is a HEIC file? The iPhone photo format explained"),
    "learn/what-is-hdr10-plus/index.html": ("What is HDR10+?", "What is HDR10+? Dynamic HDR metadata explained"),
}

DESCRIPTIONS = {
    "free-vs-pro/index.html": (
        "Crisp restores and upscales video offline on Mac and Windows. Free, with no account or time limit. One payment, no subscription.",
        "Crisp restores and upscales video on your own Mac or PC. Free, no account; enhanced videos stop at 15 seconds and carry a small mark. Pro removes both.",
    ),
}

#: every door a search engine may index: they carry the full social tag set (a door with a noindex line is not listed)
SOCIAL_PAGES = ("download/index.html", "pricing/index.html", "facts/index.html", "de/download/index.html",
                "pt-br/download/index.html", "es/descargar/index.html", "ja/download/index.html")
SOCIAL_REFERENCE = "how-to/compress-video-on-mac/index.html"

MASK = re.compile(r"<script\b.*?</script>|<style\b.*?</style>|<!--.*?-->", re.S | re.I)


def mask(source: str) -> tuple[str, list[str]]:
    held: list[str] = []

    def keep(match: re.Match) -> str:
        held.append(match.group(0))
        return f"\x00{len(held) - 1}\x00"

    return MASK.sub(keep, source), held


def unmask(source: str, held: list[str]) -> str:
    return re.sub(r"\x00(\d+)\x00", lambda m: held[int(m.group(1))], source)


def text_of(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def attr(value: str) -> str:
    return html.escape(value, quote=True)


def page_lang(source: str) -> str:
    found = re.search(r'<html[^>]*\blang="([^"]+)"', source)
    return found.group(1) if found else "en"


def add_main(masked: str) -> str:
    if re.search(r"<main\b", masked):
        return masked
    first, last = masked.find("<article"), masked.rfind("</article>")
    if first != -1 and last != -1 and masked.count("<article") == masked.count("</article>"):
        end = last + len("</article>")
        return masked[:first] + "<main>" + masked[first:end] + "</main>" + masked[end:]
    footer = masked.find("<footer")
    header, nav = masked.find("</header>"), masked.find("</nav>")
    if footer == -1 and header == -1 and nav == -1:
        body = re.search(r"<body\b[^>]*>", masked)
        close = masked.rfind("</body>")
        if not body or close == -1:
            return masked
        tail = re.search(r"(?:\s|\x00\d+\x00)*$", masked[:close])
        end = tail.start() if tail else close
        return masked[:body.end()] + "\n<main>" + masked[body.end():end] + "</main>\n" + masked[end:]
    if footer == -1:
        return masked
    if header != -1 and header < footer:
        start = header + len("</header>")
    elif nav != -1 and nav < footer:
        start = nav + len("</nav>")
    else:
        return masked
    return masked[:start] + "\n<main>" + masked[start:footer] + "</main>\n" + masked[footer:]


TABLE = re.compile(r"<table\b([^>]*)>", re.I)
HEADING = re.compile(r"<h([1-4])\b[^>]*>(.*?)</h\1>", re.S | re.I)


def name_tables(masked: str) -> str:
    headings = [(m.start(), text_of(m.group(2))) for m in HEADING.finditer(masked)]
    out, last = [], 0
    for match in TABLE.finditer(masked):
        attrs = match.group(1)
        closing = masked.find("</table>", match.end())
        body = masked[match.end():closing if closing != -1 else len(masked)]
        if re.search(r"\b(aria-label|aria-labelledby|title)\s*=", attrs) or re.search(r"<caption\b", body, re.I):
            continue
        before = [text for pos, text in headings if pos < match.start() and text]
        if not before:
            continue
        label = before[-1][:110].rstrip(" :.,-")
        out.append(masked[last:match.end() - 1] + f' aria-label="{attr(label)}">')
        last = match.end()
    return "".join(out) + masked[last:] if out else masked


ANCHOR = re.compile(r"<a\b([^>]*)>(.*?)</a>", re.S | re.I)


def where_from(href: str, lang: str) -> str | None:
    src = (parse_qs(urlparse(html.unescape(href)).query).get("src") or [""])[0]
    words = WHERE.get(lang) or WHERE["en"]
    key = None
    if "pbox-top" in src or src.endswith("-top") or re.search(r"pbox-1(?:-|$)", src):
        key = "top"
    elif "pbox-end" in src or "pbox-bottom" in src or src.endswith(("-end", "-bottom")) or re.search(r"pbox-2(?:-|$)", src):
        key = "end"
    elif src.endswith("-cta"):
        key = "cta"
    elif src.startswith("home-"):
        for needle, name in (("final", "final"), ("download-section", "download"), ("buy-card", "buy"),
                             ("pricing", "pricing"), ("hero", "hero")):
            if needle in src:
                key = name
                break
    return words.get(key) if key else None


def internal(href: str) -> bool:
    return href.startswith("/") or urlparse(html.unescape(href)).netloc in ("crispvideo.app", "www.crispvideo.app")


SITE_NAMES = {
    "en": {"": "main site", "de": "German site", "es": "Spanish site", "ja": "Japanese site", "pt-br": "Portuguese site"},
    "es": {"": "sitio principal", "de": "sitio en alemán", "es": "sitio en español", "ja": "sitio en japonés", "pt-br": "sitio en portugués"},
    "pt-br": {"": "site principal", "de": "site em alemão", "es": "site em espanhol", "ja": "site em japonês", "pt-br": "site em português"},
    "de": {"": "Hauptseite", "de": "deutsche Seite", "es": "spanische Seite", "ja": "japanische Seite", "pt-br": "portugiesische Seite"},
    "ja": {"": "メインサイト", "de": "ドイツ語サイト", "es": "スペイン語サイト", "ja": "日本語サイト", "pt-br": "ポルトガル語サイト"},
}


def destination(href: str, lang: str = "en") -> str:
    parts = urlparse(html.unescape(href))
    if parts.scheme in ("http", "https") and parts.netloc not in ("crispvideo.app", "www.crispvideo.app"):
        return parts.netloc.removeprefix("www.")
    names = SITE_NAMES.get(lang) or SITE_NAMES["en"]
    key = parts.path.strip("/")
    if key in ("", "de", "es", "ja", "pt-br"):
        return names[key]
    return key or names[""]


def label_links(masked: str, lang: str) -> str:
    anchors = []
    # The footer's company list is one fixed block that sitewide_chrome writes and compares whole: its plain Pricing, Download and
    # Support links keep their own words and rename nothing else on the page.
    footer = re.search(r'<ul class="kco-list">.*?</ul>', masked, re.S)
    for match in ANCHOR.finditer(masked):
        if footer and footer.start() <= match.start() < footer.end():
            continue
        href = re.search(r'\bhref="([^"]*)"', match.group(1))
        if not href:
            continue
        label = re.search(r'\baria-label="([^"]*)"', match.group(1))
        name = html.unescape(label.group(1)) if label else text_of(match.group(2))
        anchors.append((match, href.group(1), name, bool(label)))
    groups: dict[str, set[str]] = {}
    for _, href, name, _ in anchors:
        groups.setdefault(name.lower(), set()).add(href)
    colliding = {name for name, hrefs in groups.items() if len(hrefs) > 1 and name}
    first_href: dict[str, str] = {}
    for _, href, name, _ in anchors:
        first_href.setdefault(name.lower(), href)
    wanted = []
    for match, href, name, labelled in anchors:
        if name.lower() not in colliding or labelled:
            continue
        place = where_from(href, lang) if internal(href) else None
        if place is None and href == first_href[name.lower()]:
            continue
        wanted.append((match, href, name, place or destination(href, lang), place is None))
    by_text: dict[str, set[str]] = {}
    for _, href, name, place, _ in wanted:
        by_text.setdefault(f"{name}, {place}".lower(), set()).add(href)
    out, last = [], 0
    for match, href, name, place, fallback in wanted:
        if fallback and len(by_text[f"{name}, {place}".lower()]) > 1:
            parts = urlparse(html.unescape(href))
            place = (parts.netloc.removeprefix("www.") if parts.netloc else "crispvideo.app") + parts.path.rstrip("/")
            place = place.removesuffix("/index.html") + (f"#{parts.fragment}" if parts.fragment else "")
        text = f"{name}, {place}"
        out.append(masked[last:match.start()] + '<a' + match.group(1) + f' aria-label="{attr(text)}"' + masked[match.start() + 2 + len(match.group(1)):match.end()])
        last = match.end()
    return "".join(out) + masked[last:] if out else masked


LABEL_FIRST = re.compile(r'<a aria-label="([^"]*)"([^<>]*)>')


PBOX_BLOCK = re.compile(r'<aside class="pbox" data-pbox="(top|end)">.*?</aside>', re.S)


def label_box(box_html: str, where: str, lang: str = "en") -> str:
    """Every link in a product box says where it is, so the top box and the end box never repeat the same link names."""
    place = (WHERE.get(lang) or WHERE["en"])[where]

    def one(match: re.Match) -> str:
        if re.search(r"\baria-label=", match.group(1)) or not re.search(r"\bhref=", match.group(1)):
            return match.group(0)
        return f'<a{match.group(1)} aria-label="{attr(text_of(match.group(2)) + ", " + place)}">{match.group(2)}</a>'

    return ANCHOR.sub(one, box_html)


def label_boxes(masked: str, lang: str) -> str:
    return PBOX_BLOCK.sub(lambda m: label_box(m.group(0), m.group(1), lang), masked)


_REFERENCE: list[str] = []


def finish(path, source: str) -> str:
    """The last step of a generator that writes whole pages: the same result the one-off script gives."""
    if not _REFERENCE:
        _REFERENCE.append((SITE / SOCIAL_REFERENCE).read_text(encoding="utf-8"))
    return fix_page(site_relative(Path(path)), source, _REFERENCE[0])


def site_relative(path: Path) -> str:
    """The page's route inside the site, also for a generator's copy of the site in a temporary folder."""
    try:
        return path.relative_to(SITE).as_posix()
    except ValueError:
        parts = path.parts
        for start in range(1 if path.is_absolute() else 0, len(parts)):
            candidate = Path(*parts[start:])
            if (SITE / candidate).is_file():
                return candidate.as_posix()
    return path.name


def fix_forms(masked: str) -> str:
    return re.sub(r'<form class="oldmac"(?![^>]*\bmethod=)', '<form method="post" class="oldmac"', masked)


def fix_about(source: str) -> str:
    source = source.replace('"mainEntity":{"@type":"Organization","name":"Kerr & Company LLC",',
                            '"mainEntity":{"@type":"Organization","name":"Crisp Video","legalName":"Kerr & Company LLC",')
    return source.replace('"itemOffered":{"@type":"SoftwareApplication","name":"Crisp Video","operatingSystem"',
                          '"itemOffered":{"@type":"SoftwareApplication","name":"Crisp Video","applicationCategory":"MultimediaApplication","operatingSystem"')


def fix_title(source: str, old: str, new: str) -> str:
    for pattern in (f"<title>{old}</title>", f'<meta property="og:title" content="{old}">', f'<meta name="twitter:title" content="{old}">'):
        source = source.replace(pattern, pattern.replace(old, new))
    return source


def fix_description(source: str, old: str, new: str) -> str:
    for kind in ('<meta name="description" content="', '<meta property="og:description" content="', '<meta name="twitter:description" content="'):
        source = source.replace(kind + old + '"', kind + new + '"')
    return source


def fix_og_url(source: str) -> str:
    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', source)
    og = re.search(r'<meta property="og:url" content="([^"]+)"', source)
    if canonical and og and canonical.group(1) != og.group(1):
        return source.replace(og.group(0), f'<meta property="og:url" content="{canonical.group(1)}"', 1)
    return source


def fix_social(source: str, reference: str) -> str:
    wanted = ["og:url", "og:image", "og:image:width", "og:image:height", "og:description", "twitter:card", "twitter:image"]
    have = set(re.findall(r'<meta (?:property|name)="((?:og|twitter):[a-z:]+)"', source))
    canonical = re.search(r'<link rel="canonical" href="([^"]+)"', source)
    description = re.search(r'<meta name="description" content="([^"]*)"', source)
    lines = []
    for key in wanted:
        if key in have:
            continue
        if key == "og:url" and canonical:
            lines.append(f'<meta property="og:url" content="{canonical.group(1)}">')
        elif key == "og:description" and description:
            lines.append(f'<meta property="og:description" content="{description.group(1)}">')
        else:
            found = re.search(rf'<meta (?:property|name)="{re.escape(key)}" content="[^"]*">', reference)
            if found and key not in ("og:url", "og:description"):
                lines.append(found.group(0))
    if not lines:
        return source
    anchor = re.search(r'<meta property="og:title"[^>]*>|<meta name="twitter:title"[^>]*>', source)
    if not anchor:
        return source
    return source[:anchor.end()] + "\n" + "\n".join(lines) + source[anchor.end():]


FONT_PRELOADS = ("dmsans-latin.woff2", "bricolage-700.woff2")
FONT_PRELOAD_TAG = '<link rel="preload" href="/fonts/{}" as="font" type="font/woff2" crossorigin>'
FONT_PRELOAD_ANY = re.compile(r'<link rel="preload" href="/fonts/[^"]+" as="font" type="font/woff2" crossorigin>')


def add_font_preloads(source: str) -> str:
    """Every page that uses the site stylesheet asks for the two web fonts its text uses before the stylesheet is parsed.

    Without it the text first paints in the fallback font and reflows when DM Sans and Bricolage Grotesque
    arrive: 0.149 layout shift on /pricing/ at 375px, 0.032 on /download/ (measured 17 Dec; with the fonts
    blocked the shift is 0.000, with these two preloads it is 0.000 at 375px and 1280px on /download/,
    /pricing/, a /vs/ page and a /best/ page). The stylesheet asks for Bricolage at weight 600, which is the
    bricolage-700 file; a page that already preloads bricolage-500 for its own markup keeps it.
    """
    if "/style.css" not in source and not FONT_PRELOAD_ANY.search(source):
        return source
    missing = [name for name in FONT_PRELOADS if FONT_PRELOAD_TAG.format(name) not in source]
    if not missing:
        return source
    tags = "".join(FONT_PRELOAD_TAG.format(name) for name in missing)
    existing = list(FONT_PRELOAD_ANY.finditer(source))
    if existing:
        at = existing[-1].end()
    else:
        at = source.find('<link rel="stylesheet"')
        if at == -1:
            at = source.find("</head>")
        if at == -1:
            return source
    return source[:at] + tags + source[at:]


def fix_page(rel: str, source: str, reference: str) -> str:
    lang = page_lang(source)
    masked, held = mask(source)
    masked = add_main(masked)
    masked = name_tables(masked)
    masked = LABEL_FIRST.sub(r'<a\2 aria-label="\1">', masked)
    masked = label_boxes(masked, lang)
    masked = label_links(masked, lang)
    masked = fix_forms(masked)
    updated = unmask(masked, held)
    if rel == "about/index.html":
        updated = fix_about(updated)
    if rel in TITLES:
        updated = fix_title(updated, *TITLES[rel])
    if rel in DESCRIPTIONS:
        updated = fix_description(updated, *DESCRIPTIONS[rel])
    if rel in SOCIAL_PAGES:
        updated = fix_social(updated, reference)
    updated = fix_og_url(updated)
    updated = add_font_preloads(updated)
    return updated


def pages() -> list[Path]:
    return sorted(p for p in SITE.rglob("*.html") if not (SKIP_DIRS & set(p.relative_to(SITE).parts)))


def main(argv: list[str]) -> int:
    check = "--check" in argv
    reference = (SITE / SOCIAL_REFERENCE).read_text(encoding="utf-8")
    changed = []
    for path in pages():
        rel = path.relative_to(SITE).as_posix()
        source = path.read_text(encoding="utf-8")
        updated = fix_page(rel, source, reference)
        if updated != source:
            changed.append(rel)
            if not check:
                path.write_text(updated, encoding="utf-8")
    print(f"{'would change' if check else 'changed'} {len(changed)} pages")
    for rel in changed[:5]:
        print("  ", rel)
    return 1 if check and changed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
