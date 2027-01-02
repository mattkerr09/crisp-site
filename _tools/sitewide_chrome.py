"""Site-wide chrome every page carries: Bing's site verification tag, the "Made by Kerr & Company" footer link, and
the founding-offer bar.

CEO order, 2026-10-13 (Bing): the footer block is now ONE link, to the company, and nothing links to a sister site (see
SIBLINGS below for why). Earlier orders in this docstring describe the block as it used to be.

CEO order, 2026-09-26 (on Matthew's "AI-search visibility fixes, all site-side"):
  · <meta name="msvalidate.01" …> in EVERY page head — the Kerr & Company Bing account's code, the one that
    already verifies all 8 sites;
  · a footer block "More from Kerr & Company" on every page, plain followed links, wording exactly as ordered.

CEO order, 2026-09-28 (Matthew: "make the discount banner go across all pages of every website, not just the
home pages"): the founding bar on EVERY page — the homepage's own mount tag, copied verbatim so the offer is
stated in one place — EXCEPT /thank-you/ (a buyer who has just paid must not be offered a discount) and pages
that canonicalise to another URL (merge stubs). Experiment arms get it too: identical site-wide chrome on
treatment and control does not bias the read.

Run after adding or regenerating pages, or changing track.js or sale-bar.js.
It refreshes the script URLs in place and leaves current pages alone.
After changing the sale-bar stamp, run python3 _tools/offer.py --write
to regenerate the inline offer script that shares the bar's clock.

    python3 _tools/sitewide_chrome.py          # apply
    python3 _tools/sitewide_chrome.py --check  # exit 1 for missing or stale chrome
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import topbar_tags
from gate_price_words import Document
from llms_txt import MOUNT_OPEN, founding_mount_from_facts

SITE = Path(__file__).resolve().parents[1]

MSVALIDATE = '<meta name="msvalidate.01" content="34D102FD9C044A2BDA597B176842725B" />'

#: CEO order, 2026-10-13 (Matthew: "fix bing ... make sure we dont make the same mistakes that made us stop getting sales"):
#: ONE off-site link in the footer, to the company, and no link to any sister site from any page. outlier.host's Bing
#: impressions went from 45-89 a day to 8 and then to 0 within a day of a block of links to every sibling domain going
#: onto 171 of its pages: Bing reads sitewide links between commonly owned sites as a link scheme, and Bing feeds ChatGPT
#: search, where the early buyers came from. This file used to list five sister sites and the company on every page.
#: The sister sites may still be NAMED in plain text; they are not linked. _tools/gate_sibling_links.py fails the push, and
#: tests/test_no_page_links_to_a_sibling_domain_outside_about.py fails the build, on any link to one outside /about/.
SIBLINGS = [("Made by Kerr &amp; Company", "https://kerrandcompanyholdings.com/")]
KCO = ('<div class="kco" data-kco><ul class="kco-list">'
       + "".join(f'<li><a href="{u}">{n}</a></li>' for n, u in SIBLINGS)
       # our own pages, not sister sites, so the one-off-site-link rule above still holds: support (2026-12-21), and pricing and
       # download (CEO, 2026-12-22: Google did not know /pricing/, which 2 of 199 pages linked to), and the facts page. Plain links with no data-track,
       # so track.js counts them as nothing and the Buy and Download numbers stay comparable.
       + (OWN_LINKS := '<li><a href="https://crispvideo.app/pricing/">Pricing</a></li>'
                       '<li><a href="https://crispvideo.app/download/">Download</a></li>'
                       '<li><a href="https://crispvideo.app/facts/">Facts</a></li>'
                       '<li><a href="https://crispvideo.app/support/">Support</a></li>')
       + "</ul></div>")

#: THE TRANSLATED HOME PAGES, one row in the footer of every English page but the home page and the legal pages (Search desk,
#: 2026-12-22): the 39 translated pages could not be reached by following links from the home page.
LANGUAGES = [("es", "/es/", "Español"), ("de", "/de/", "Deutsch"), ("pt-BR", "/pt-br/", "Português"), ("ja", "/ja/", "日本語")]
LANG_ROW = ('<p class="lang-row">'
            + " &middot; ".join(f'<a lang="{c}" hreflang="{c}" href="{u}">{n}</a>' for c, u, n in LANGUAGES) + "</p>")
LANG_ROW_RE = re.compile(r'\n  <p class="lang-row">.*?</p>', re.S)

#: The homepage's older, longer cross-sell ("Also built by the same person") is REPLACED by the standard block,
#: so the page does not carry two.
HOME_SIBLING = re.compile(r'  <div class="wrap foot foot-sibling">\n.*?\n  </div>\n(?=</footer>)', re.S)


#: Plausible custom events ("Download" on every Crisp.dmg link, "Buy" on every checkout link) — first-party
TRACK_FILE = SITE / "track.js"
TRACK_RE = re.compile(r'<script src="/track\.js(?:\?v=[0-9a-f]+)?" defer></script>')


def track_tag(path: Path) -> str:
    from sale_space import stamp
    return f'<script src="/track.js?v={stamp(path.read_bytes())}" defer></script>'


# Text-only fixtures import the chrome helpers without shipping scripts.
TRACK = track_tag(TRACK_FILE) if TRACK_FILE.is_file() else None
SALE_FILE = SITE / "sale-bar.js"
if SALE_FILE.is_file():
    import sale_space
    SALE_BAR, SALE_CUTOFF = sale_space.generate(SALE_FILE.read_bytes())
else:
    # Historical text-only checkouts predate the kit script.
    SALE_BAR = None
    SALE_CUTOFF = None
HEAD_END = re.compile(r'^[ \t]*</head>|</head>', re.I | re.M)
META_REFRESH = re.compile(r'''<meta\b[^>]*\shttp-equiv\s*=\s*(?:"refresh"|'refresh'|refresh(?=[\s/>]))''', re.I)


KCO_BLOCK = re.compile(r'<div class="kco" data-kco>.*?</ul></div>', re.S)
ARMS_FILE = Path.home() / "ops" / "search" / "ARMS.md"

# THE NAV BUTTON AND THE FOOTER SAY MAC OR PC (CEO, 2026-11-05). A Windows visitor reading "Download for Mac" in the bar is a lost
# download: the bar now says "Download" and opens /download/, which shows both, tagged nav-download (track.js counts it as the
# "Download Page" event). The footer says "for Mac and PC" only for what runs on Windows: the video upscaler and the timeline editor
# (the editor ran in the real Windows window in the Store screenshots); the photo upscaler and the auto-editor stay "for Mac" until a
# Windows run proves them. NAVIGATION IS NOT CONTENT: both sit outside <article>, so content_hash ignores them and no page is re-dated.
NAV_OLD = '<a class="btn" href="https://crispvideo.app/#download">Download for Mac</a>'
NAV_NEW = '<a class="btn" data-track="nav-download" href="https://crispvideo.app/download/">Download</a>'
#: The nav link goes to the clean download page of its language. It used to carry ?src=nav-download, which made a second URL for a
#: page the site audit then crawled as a duplicate (CEO ask 2026-12-21, Crawlability). track.js counts the link by its
#: data-track="nav-download" attribute and by /download/ in the href, not by the query, so the click count does not need it.
NAV_QUERY = re.compile(r'(<a\b[^>]*\bdata-track="nav-download"[^>]*\bhref="[^"?]*)\?src=nav-download(")')
FOOTER_OLD_NEW = {
    "offline AI video &amp; photo upscaler and auto-editor for Mac.":
        "offline AI video &amp; photo upscaler and auto-editor for Mac, and a video upscaler and editor for Windows.",
    "offline AI video upscaler + full timeline editor for Mac.":
        "offline AI video upscaler + full timeline editor for Mac and PC.",
}


def arms() -> set[str]:
    """The arms of a running experiment (~/ops/search/ARMS.md): their copy and links do not change mid-read, so an
    existing footer on an arm is left exactly as it is. Refuses to guess if the file is missing."""
    if not ARMS_FILE.is_file():
        raise SystemExit("sitewide_chrome: ~/ops/search/ARMS.md is missing — refusing to guess which pages are arms")
    return {m.group(1) for m in re.finditer(r"^crispvideo\.app \| (/\S+/) \|", ARMS_FILE.read_text(), re.M)}


def is_arm(p: Path) -> bool:
    try:
        rel = "/" + p.parent.relative_to(SITE).as_posix() + "/"
    except ValueError:
        return False
    return p.name == "index.html" and rel in arms()


# THE BAR IS DRAWN BEFORE THE FIRST PAINT (Crisp, 2026-11-10). founding.js inserts the launch-price bar as the first thing in
# <body>. Loaded with `defer` at the end of the page, it ran after the browser had already painted the page, so the bar arrived
# 0.4 s in and pushed the whole page down by its own height (61 px on a phone): Lighthouse measured CLS 0.069 on the home page
# from that one shift (layout-shift source: div.hero, moved 57 -> 118 px). The mount and the bar's script now sit FIRST in <body>,
# so the bar is in place before anything below it is laid out.
# THE SCRIPT IS INLINE, NOT <script src>. The first version (66a86761) loaded /founding.js there as a plain blocking script: CLS
# went to 0, but the live home page's mobile Lighthouse Performance fell from 97 to 86 (LCP 2.4 -> 4.2 s), because over HTTP/2
# the simulated download of the blocking script queued behind the five video posters. On a local HTTP/2 copy, two runs each:
# old deferred 89 (LCP 3.6 s, CLS 0.069), blocking 87 (4.0 s, CLS 0), inline 91 (3.5 s, CLS 0). So founding.js's own text is
# written into each page, and founding.js stays the one source: this tool copies it (founding_script) and the tests fail any
# page whose copy differs. The mount has no margin: at the top of the page an empty mount (a visitor who closed the bar, or
# after the offer ends) must take no room. Measured and recorded in ~/ops/launch/crisp/cls-founding-bar-2026-11-10.md.
FOUNDING_JS = SITE / "founding.js"
MOUNT = MOUNT_OPEN + r'</div>'
INLINE_START = "(function () {\n  if (window.__kcFounding) return;"
#: any version of the inline bar (a stale copy is replaced by apply())
FOUNDING_RE = re.compile(MOUNT + r'\n<script>\(function \(\) \{\n  if \(window\.__kcFounding\) return;.*?</script>\n?', re.S)
#: the earlier placements, migrated by apply(): deferred before </body> (until 10 Nov) and blocking src first in <body> (66a86761)
FOUNDING_SRC_RE = re.compile(MOUNT + r'\n<script src="/founding\.js"></script>\n?')
#: The deferred pair used to stay in retired pages. Keep the newline before it when retiring it.
FOUNDING_SRC = '<script src="/founding.js" defer></script>'
FOUNDING_OLD_RE = re.compile(r'(?P<before>\n?)' + MOUNT + r'\n' + re.escape(FOUNDING_SRC) + r'(?P<after>\n?)')
BODY_OPEN = re.compile(r'<body[^>]*>\n?')
REDIRECT_STUB = re.compile(r'<meta\s+http-equiv="refresh"\s+content="0;\s*url=', re.I)


def has_bar(s: str) -> bool:
    """The page carries the bar's mount (an inline copy of founding.js reads selectors like [data-founding-copy] too)."""
    return re.search(r'<div data-founding[\s>]', s) is not None


def is_founding_script(src: str | None, text: str) -> bool:
    return src == "/founding.js" or "window.__kcFounding" in text


def has_founding_markup(s: str) -> bool:
    if has_bar(s):
        return True
    return any(n.tag == "div" and "data-founding" in n.attrs
               or n.tag == "script" and is_founding_script(n.attrs.get("src"), n.text())
               for n in Document(s).root.walk())


def founding_script(path: Path | None = None) -> str:
    """founding.js as each page runs it: the file's code, without its first line (the upstream-reviewed sha, a comment that
    the shipped-comments gate keeps out of pages)."""
    first, rest = (path or FOUNDING_JS).read_text(encoding="utf-8").split("\n", 1)
    assert first.startswith("// upstream-reviewed:"), "founding.js: the upstream-reviewed line moved"
    rest = rest.strip()
    assert rest.startswith(INLINE_START), "founding.js no longer starts with its run-once guard; update INLINE_START"
    assert "</script" not in rest.lower() and "<!--" not in rest, "founding.js holds text that would end an inline script"
    return rest


def founding_mount() -> str:
    """Return the home mount verbatim, or rebuild it from the offer's facts."""
    home = (SITE / "index.html").read_text()
    if m := re.search(MOUNT, home):
        return m.group(0)
    return founding_mount_from_facts(SITE)


def founding_tag() -> str:
    import sale_clock
    mount = founding_mount()
    end = sale_clock.parse(re.search(r'data-ends="([^"]+)"', mount).group(1))
    if sale_clock.now() >= end:
        return ""
    return mount + "\n<script>" + founding_script() + "</script>"


def founding_first_in_body(s: str) -> bool:
    """The bar's mount + its current inline script are the first thing in <body>, so the bar is drawn before the page below."""
    b = BODY_OPEN.search(s)
    return bool(b and (tag := founding_tag()) and s.startswith(tag, b.end()))


def _strip_founding(s: str, *, ended: bool) -> str:
    s = FOUNDING_OLD_RE.sub(r'\g<before>' if ended else r'\g<after>', s)
    for rx in (FOUNDING_SRC_RE, FOUNDING_RE):
        s = rx.sub("", s)
    return s


def _founding_current(s: str, p: Path) -> str:
    tag = founding_tag()
    if not tag:
        return _strip_founding(s, ended=True)
    if s.count(tag) == 1 and founding_first_in_body(s):
        return s
    s = _strip_founding(s, ended=False)
    assert not has_bar(s), f"{p}: a founding mount this tool does not recognise is still on the page"
    b = BODY_OPEN.search(s)
    assert b and s.count("<body") == 1, f"{p}: expected one <body>"
    head = s[:b.end()] if b.group(0).endswith("\n") else s[:b.end()] + "\n"
    return head + tag + "\n" + s[b.end():]


# Localized pages own their translated footer, sale line and expiry scripts.
# The shared bar renders English, so apply() removes old copies from those pages.
def language(p: Path) -> str | None:
    """A localized folder is owned by its strings module."""
    try:
        parts = p.relative_to(SITE).parts
    except ValueError:
        return None
    if len(parts) < 2:
        return None
    lang = parts[0]
    from lang_pages import strings_module
    if re.fullmatch(r"[a-z]{2,8}(?:-[a-z0-9]{1,8})*", lang) and Path(__file__).with_name(strings_module(lang) + ".py").is_file():
        return lang
    return None


def kco_words(words) -> str:
    """The footer block in a translation's own words. Pricing and Download open that language's own pages; Facts and Support are
    English."""
    out = (KCO.replace("Made by Kerr &amp; Company", words.FOOTER["made_by"])
           .replace(">Pricing</a>", f'>{words.FOOTER["pricing"]}</a>').replace(">Download</a>", f'>{words.FOOTER["download"]}</a>')
           .replace(">Support</a>", f'>{words.FOOTER["support"]}</a>')
           .replace(">Facts</a>", f'>{words.FOOTER["facts"]}</a>'))
    routes = dict(words.ROUTES)
    for path in ("/pricing/", "/download/"):
        out = out.replace(f'href="https://crispvideo.app{path}"', f'href="https://crispvideo.app{routes.get(path, path)}"')
    return out


def kco_for(p: Path) -> str:
    lang = language(p)
    if lang:
        from lang_pages import load_words
        return kco_words(load_words(lang))
    return KCO


def wants_founding(p: Path, s: str) -> bool:
    if p == SITE / "index.html" or p.name != "index.html" or p.parent.name == "thank-you":
        return False
    if language(p):
        return False
    try:
        rel = "/" + p.parent.relative_to(SITE).as_posix() + "/"
    except ValueError:          # a page outside the site tree (the gate's own fixture): judge it on its canonical alone
        return "rel=\"canonical\"" not in s
    m = re.search(r'<link rel="canonical" href="https://crispvideo\.app(/[^"]*)"', s)
    return not (m and m.group(1) != rel)     # a merge stub points elsewhere: no offer on it


# TABLE ROWS HAVE ROW HEADERS (Crisp, 2026-11-10). Lighthouse marked every inner page with a comparison table down to
# Accessibility 96 ("<td> elements in a large <table> do not have table headers"): the first column labels each row but was a plain
# <td>, so a screen reader announced the cells with no row name. The home page's tables were fixed by hand earlier that day; this
# makes it the rule for every page. A body row whose first cell is a <td> AND which has other <td> cells becomes <th scope="row">
# for that first cell. Rows inside <thead>, header rows (a corner <td> followed only by <th>), single-cell rows and rows that
# already start with a <th> are left alone. style.css styles tbody th[scope=row] exactly like the old first column, so nothing
# moves on the page. German pages (generated by de_pages.py) and experiment arms are left alone.
_TABLE = re.compile(r"<table\b.*?</table>", re.S)
_THEAD = re.compile(r"<thead\b.*?</thead>", re.S)
_ROW = re.compile(r"<tr\b[^>]*>.*?</tr>", re.S)
_FIRST_TD = re.compile(r"(<tr\b[^>]*>\s*)<td\b([^>]*)>(.*?)</td>", re.S)


def _row_header(row: str) -> str:
    cells = re.findall(r"<(t[dh])\b", row)
    if not cells or cells[0] != "td" or "td" not in cells[1:]:
        return row
    return _FIRST_TD.sub(lambda m: f'{m.group(1)}<th scope="row"{m.group(2)}>{m.group(3)}</th>', row, count=1)


def row_headers(s: str) -> str:
    def table(m: re.Match) -> str:
        t = m.group(0)
        parts, last = [], 0
        for h in _THEAD.finditer(t):          # never touch a header section
            parts.append(_ROW.sub(lambda r: _row_header(r.group(0)), t[last:h.start()]))
            parts.append(h.group(0))
            last = h.end()
        parts.append(_ROW.sub(lambda r: _row_header(r.group(0)), t[last:]))
        return "".join(parts)
    return _TABLE.sub(table, s)


def wants_row_headers(p: Path) -> bool:
    return not language(p) and not is_arm(p)


def pages() -> list[Path]:
    # A redirect stub only needs cleanup if it still has founding markup after the sale.
    out = []
    for p in SITE.rglob("*.html"):
        if ".git" in p.parts or "_tools" in p.parts:
            continue
        source = p.read_text(errors="replace")
        if not REDIRECT_STUB.search(source) or (has_founding_markup(source) and not founding_tag()):
            out.append(p)
    return sorted(out)


def has_footer(s: str) -> bool:
    return "</footer>" in s


def sale_ended() -> bool:
    import sale_clock
    return SALE_CUTOFF is not None and sale_clock.now() >= SALE_CUTOFF


def add_sale_bar(source: str) -> str:
    """The sale bar, and before it the fixed top bar (topbar_tags.py), so a generated page is built with both."""
    source = _add_sale_bar(source)
    return topbar_tags.stamp(source, "") if (topbar_tags.SITE / "topbar.js").is_file() else source


def _add_sale_bar(source: str) -> str:
    if not HEAD_END.search(source) or META_REFRESH.search(source) or sale_ended():
        return source
    if SALE_BAR is None:
        raise FileNotFoundError(SALE_FILE)
    source = sale_space.BLOCK.sub("", source)
    end = HEAD_END.search(source)
    before = source[:end.start()]
    # Refresh in place on either a shared line or a standalone line.
    tags = list(sale_space.TAG.finditer(before))
    if len(tags) == 1 and before[tags[0].end():] in ("", "\n"):
        return source[:tags[0].start()] + SALE_BAR + source[tags[0].end():]
    before = sale_space.TAG.sub("", before)
    return before + SALE_BAR + ("\n" if before.endswith("\n") else "") + source[end.start():]


def excludes_sale_bar(p: Path) -> bool:
    relative = p.relative_to(SITE) if p.is_relative_to(SITE) else p
    return relative == Path("index.html") or p.name.lower() == "404.html" or any(
        part.lower().removesuffix(".html") in {"thank-you", "thankyou", "thanks"} for part in relative.parts
    )


def max_offer(source: str) -> str:
    """Keep the Mac offer visible even on pages without a Max section."""
    import offer
    from llms_txt import MAX_STATUS
    if '</main>' not in source or 'Video Max' in source:
        return source
    lang = offer.language(source)
    words = offer.WORDS.get(lang)
    message = getattr(words, 'MAX_STATUS', MAX_STATUS)
    return source.replace('</main>', f'<p class="wrap">{message}</p></main>', 1)


def wants_languages(p: Path, s: str) -> bool:
    """An English inner page with our footer. The home page holds still, and the legal pages are pinned word for word."""
    if p == SITE / "index.html" or p.name != "index.html" or p.is_relative_to(SITE / "legal") or language(p) or is_arm(p):
        return False
    return p.is_relative_to(SITE) and p.parent.name != "thank-you" and "data-kco" in s


def language_row(p: Path, s: str) -> str:
    s = LANG_ROW_RE.sub("", s)
    if wants_languages(p, s):
        s = KCO_BLOCK.sub(lambda m: m[0] + "\n  " + LANG_ROW, s, count=1)
    return s


def apply(p: Path) -> bool:
    s = o = p.read_text()
    if REDIRECT_STUB.search(s):
        s = max_offer(s)
        if has_founding_markup(s) and not founding_tag():
            s = _strip_founding(s, ended=True)
        if s != o:
            p.write_text(s)
        return s != o
    if MSVALIDATE not in s:
        m = re.search(r'<meta name="viewport"[^>]*>\n?', s)
        assert m, f"{p}: no viewport meta to anchor the verification tag"
        s = s[:m.end()] + ("" if m.group(0).endswith("\n") else "\n") + MSVALIDATE + "\n" + s[m.end():]
    # A footer whose block predates a wording change is regenerated in place — except on an experiment arm.
    if "data-kco" in s and kco_for(p) not in s and not is_arm(p):
        s, n = KCO_BLOCK.subn(lambda _m: kco_for(p), s)
        assert n == 1, f"{p}: expected one kco block to refresh, found {n}"
    if has_footer(s) and "data-kco" not in s:
        if p == SITE / "index.html":
            assert HOME_SIBLING.search(s), "homepage: the sibling block moved — update HOME_SIBLING"
            s = HOME_SIBLING.sub('  <div class="wrap foot foot-sibling">\n    ' + KCO + '\n  </div>\n', s)
        else:
            # inside the footer's .wrap, after whatever the page already says there
            assert s.count("</footer>") == 1, f"{p}: expected one </footer>"
            s, n = re.subn(r"</div>(\s*)</footer>", lambda m: "  " + kco_for(p) + "\n</div>" + m.group(1) + "</footer>", s)
            assert n == 1, f"{p}: footer does not end in </div></footer>"
    s = language_row(p, s)
    # the Download/Buy events, on every page with a body (moved out of the homepage 2026-09-28)
    if TRACK is None:
        raise FileNotFoundError(TRACK_FILE)
    s, count = TRACK_RE.subn(TRACK, s)
    if "</body>" in s and not count:
        s = s.replace("</body>", TRACK + "\n</body>")
    if wants_founding(p, s) or p == SITE / "index.html":
        s = _founding_current(s, p)
    elif has_bar(s):
        ended = not founding_tag()
        if ended or language(p):
            s = _strip_founding(s, ended=ended)
    if wants_row_headers(p):
        s = row_headers(s)
    # the bar and the footer for a PC too; an experiment arm keeps its copy and links as they are
    if not is_arm(p):
        if NAV_OLD in s:
            assert s.count(NAV_OLD) == 1, f"{p}: expected one nav download button"
            s = s.replace(NAV_OLD, NAV_NEW)
        s = NAV_QUERY.sub(r"\1\2", s)
        for old, new in FOOTER_OLD_NEW.items():
            s = s.replace(old, new)
    if not excludes_sale_bar(p):
        s = add_sale_bar(s)
    # The reviewed legal copy is pinned (1144). As in test_max_on_every_reader_page,
    # the Mac offer belongs on reader pages only.
    if not p.is_relative_to(SITE / "legal"):
        s = max_offer(s)
    if p.is_relative_to(topbar_tags.SITE) and (topbar_tags.SITE / "topbar.js").is_file():
        s = topbar_tags.stamp(s, p.relative_to(topbar_tags.SITE).as_posix())
    if s != o:
        p.write_text(s)
        return True
    return False


def missing(p: Path) -> list[str]:
    s = p.read_text()
    out = []
    if REDIRECT_STUB.search(s):
        return ["founding markup after the sale"] if has_founding_markup(s) and not founding_tag() else out
    if excludes_sale_bar(p) or sale_ended():
        if "sale-bar.js" in s or "data-kc-sale-space" in s:
            out.append("sale-bar.js on an excluded page")
    elif (end := HEAD_END.search(s)) and not META_REFRESH.search(s):
        before = s[:end.start()]
        if SALE_BAR is None:
            # A historical fixture may include the current tag but no script to hash.
            placed = re.search(r'<script src="/sale-bar\.js\?v=[a-f0-9]{8}" data-app="crisp" defer></script>\n?\Z', before)
        else:
            placed = before.endswith("\n" + SALE_BAR + "\n") or before.endswith(SALE_BAR)
        if s.count("sale-bar.js") != 1 or not placed:
            out.append("sale-bar.js before </head>")
    head = s[:s.find("</head>")] if "</head>" in s else ""
    if head.count(MSVALIDATE) != 1:
        out.append("msvalidate")
    if has_footer(s) and s.count("data-kco") != 1:
        out.append("kco footer")
    elif has_footer(s) and kco_for(p) not in s and not is_arm(p):
        out.append("stale kco footer")
    if language_row(p, s) != s:
        out.append("language row")
    if "</body>" in s and TRACK_RE.findall(s) != [TRACK]:
        out.append("track.js")
    wants_bar, is_home = wants_founding(p, s), p == SITE / "index.html"
    has_markup = has_founding_markup(s)
    if wants_bar or is_home or has_markup:
        tag = founding_tag()
        if not tag:
            if has_markup:
                out.append("founding markup after the sale")
        elif wants_bar:
            if s.count(tag) != 1:
                out.append("founding bar")
            elif not founding_first_in_body(s):
                out.append("founding bar not first in body")
        elif is_home:
            if not (s.count(tag) == 1 and founding_first_in_body(s)):
                out.append("founding bar on the home page is stale or not first in body")
        elif has_bar(s):
            out.append("founding bar where it must not be")
    if wants_row_headers(p) and row_headers(s) != s:
        out.append("table rows without row headers")
    if not is_arm(p):
        if NAV_OLD in s:
            out.append("nav says Download for Mac")
        if NAV_QUERY.search(s):
            out.append("nav Download link carries ?src=nav-download")
        if any(old in s for old in FOOTER_OLD_NEW):
            out.append("footer says Mac only")
    return out


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    from _writer_args import flags

    if flags("--check").check:
        bad = {str(p.relative_to(SITE)): m for p in pages() if (m := missing(p))}
        print(f"checked {len(pages())} pages; missing: {bad or 'none'}")
        sys.exit(1 if bad else 0)
    changed = [p for p in pages() if apply(p)]
    print(f"updated {len(changed)} of {len(pages())} pages")
