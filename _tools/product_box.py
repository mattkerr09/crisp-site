"""The in-article product box: right after the answer, and again at the end, on every page that sells.

CEO, 2026-09-28, on Matthew's "make sure those pages and actually all pages are fully optimized to get a
sale" (~/ops/search/WHAT-WORKS-2026-09-28.md, checklist items 1 and 3): a real next step INSIDE the article,
not only the menu button — a product box right after the part that answers the question, and again at the
end, carrying Download free (and the way to Pro — a link to the buy card, not a checkout, so
the checkout exemption stays on the homepage and a Buy event still means a real checkout click), the price with its four-payment split beside it, the sale line,
the requirements and the refund promise. The audit that day found 6 pages with no in-article path at all
and 75 with one, at the very end.

EVERY FIGURE IS READ, NOT TYPED: the price, the sale, pay-in-four, the macOS and chip requirements
and the refund window come from llms_txt.facts() — the same reader llms.txt is built from — so a price or a
floor that moves regenerates every box on the next run instead of leaving 118 stale copies.

WHERE:
  top ... after the page's Quick-answer block; a page without one (the hubs) gets it before its first <h2>,
          i.e. right after the intro. Not on legal documents (the terms themselves are not a sales page).
  end ... in place of the old one-button CTA line ("Download Crisp for Mac: Free to use…") where the page
          has it, otherwise before the "Related" heading, otherwise before </article>.
NOT ON: the homepage (it IS the product page), /thank-you/, /support/ (help, no price
on it, 2026-12-21), merge stubs that canonicalise elsewhere, and the
arms of a running experiment (~/ops/search/ARMS.md) — a box is new copy and new links on the arm.

FIRST SCREEN (CEO, 2026-12-18, RULES 107/111): ChatGPT sent 29 of Crisp's 58 real downloads in a week and 1 Buy click. On the pages its
answers link to, the in-article box sits below the first screen (heading, byline and answer come first), so a short strip with the
sale line, Download and Buy sits above the answer (FIRST_SCREEN_PAGES, data-first-buy). The box below it stays as it was.

Idempotent: a re-run replaces the boxes it wrote (data-pbox) with freshly generated ones.

    python3 _tools/product_box.py          # apply
    python3 _tools/product_box.py --check  # exit 1 if a page that should carry both boxes does not
"""
from __future__ import annotations

import re
import sys
from decimal import Decimal
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    from _writer_args import flags

    _args = flags("--check")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import offer
import sale_clock
import llms_txt  # noqa: E402

SITE = Path(__file__).resolve().parents[1]
ARMS_FILE = Path.home() / "ops" / "search" / "ARMS.md"
LEGAL_DOCS = {"legal/terms", "legal/privacy", "legal/refunds"}
# Pages for Windows buyers lead with the Windows installer and show the Mac download below (CEO, 2026-11-22).
WINDOWS_FIRST_PAGES = (
    "windows",
    "vs/topaz-alternative-windows",
    "how-to/restore-vhs-tapes-with-ai-windows",
    "best/video-upscaler-for-windows",
)

# The pages ChatGPT answers link to (research/ai-visibility, fix lines C1-C9, and the learn page it sends people to): the strip goes here.
FIRST_SCREEN_PAGES = (
    "how-to/upscale-video-on-mac",
    "best/free-video-upscaler-mac",
    "learn/is-topaz-video-ai-free",
    "vs/topaz-alternative-mac",
    "vs/switch-from-topaz-video-ai-to-crisp",
    "best/ai-video-enhancer-mac",
    "how-to/restore-vhs-tapes-with-ai-windows",
    "vs/topaz-alternative-windows",
    "best/video-upscaler-for-windows",
    "for/family-archivists",
    # CEO, 1 January 2027: Buy and the free download in the first screen on the pages people on computers read.
    "vs/inshot-alternative-mac",
    "learn/why-video-looks-worse-after-uploading",
)
# On a phone the lines between the heading and the strip pushed Buy off the first screen of this page (990 px of 664, buying-path
# audit of 2026-12-22), so its strip comes straight after the heading. The introduction, byline and disclosure follow it.
UNDER_HEADING_PAGES = ("best/free-video-upscaler-mac",)
# Same audit, /windows/ (1089 px): the top box comes before the Quick answer there. Its words do not change.
BOX_BEFORE_ANSWER_PAGES = ("windows",)
# The first sentence of the strip on each page, in the words a reader (or an AI answer) can quote whole: what Crisp is, the platform,
# offline, and what it costs. A page that answers a Topaz question leads with Topaz's own price from that page's own read.
LEAD = "Crisp Video is an offline AI video enhancer for Mac and Windows: free to use, no subscription."
LEADS = {
    "best/free-video-upscaler-mac": "We make Crisp, free on Mac with no account: trim, compress and convert at any length, offline. Free AI upscales run up to 15 seconds.",
    "how-to/upscale-video-on-mac": "Crisp is a free, offline way to upscale video on a Mac, up to 4K: your videos never leave your computer.",
    "for/family-archivists": "Crisp restores old family videos, from VHS or camcorder, offline on Mac and Windows;",
}
TOPAZ_READS = {
    "vs/topaz-alternative-mac": r"Topaz Video is \$(\d+) a year, read (\d{1,2} \w+ \d{4})",
    "vs/switch-from-topaz-video-ai-to-crisp": r"<strong>\$(\d+) a year, read (\d{1,2} \w+ \d{4})</strong>",
}


def lead_for(page: str, html: str) -> str:
    """The strip's first sentence. A Topaz page quotes the Topaz price and read date the page itself states (outside the strip)."""
    page = page.strip("/")
    if page in TOPAZ_READS:
        found = re.search(TOPAZ_READS[page], STRIP.sub("", html))
        assert found, f"{page}: the page no longer states Topaz's yearly price and read date; the strip cannot quote it"
        return f"Topaz Video is ${found[1]} a year, read {found[2]}; Crisp runs offline on Mac and Windows and is paid once, with no subscription."
    return LEADS.get(page, LEAD)


STRIP = re.compile(r'<div class="first-buy" data-first-buy[^>]*>.*?</div>\n?\s*', re.S)

OLD_END_CTA = re.compile(
    r'  <p><a class="btn" href="(?:https://crispvideo\.app)?/#download">Download Crisp for Mac</a>[^\n]*?</p>\n')
BOX = re.compile(r'<aside class="pbox" data-pbox="(top|end)">.*?</aside>\n?', re.S)
def arms() -> set[str]:
    if not ARMS_FILE.is_file():
        raise SystemExit("product_box: ~/ops/search/ARMS.md is missing — refusing to guess which pages are experiment arms")
    return {m.group(1) for m in re.finditer(r"^crispvideo\.app \| (/\S+/) \|", ARMS_FILE.read_text(), re.M)}


#: Crisp's Buy route redirects to the hub with a 302 and keeps the page's src value.
BUY = "https://crispvideo.app/buy/crisp"


def buy_context(page: str, link: str) -> str:
    if page.strip("/") == "best/free-video-upscaler-mac":
        return (f'<span style="display:inline-flex;align-items:center;gap:.45rem;flex-wrap:wrap">'
                f'{link} for the whole video</span>')
    return link


def box(where: str, page: str = "") -> str:
    f = llms_txt.facts()
    src = (page.strip("/").replace("/", "-") + "-" if page.strip("/") else "") + f"pbox-{where}"
    p, now = f["price"], f["now"]
    live = llms_txt.founding_live(f)
    amount = llms_txt.current_amount(f)
    price_attrs = f' data-launch-price data-full-price="{llms_txt.money(p)}"'
    q = llms_txt.quarter
    m = llms_txt.money
    price_span = f'<span class="pbox-amt"{price_attrs}>{m(amount)}</span>'
    split = f'<span class="pbox-split"> · or 4 × {m(q(amount))}</span>' if llms_txt.bnpl_on(f, amount) else ""
    # The box's Pro link goes to the homepage's pricing section, whose Buy runs through the hub and
    # applies the sale price, so no code is shown (CEO, 2026-10-02). Two sentences,
    # not a dash (content standard, 2026-10-05). No founding line at all once the offer has ended (data-ends).
    found = (f'<p class="pbox-found">{llms_txt.price_copy(f)} '
             'The Buy button applies the sale price.</p>') if live else ""
    note = llms_txt.change_note(f)
    change = f'<p class="pbox-change">{note}</p>' if note else ""
    if not live and not note and not f.get("change"):
        change = offer.paragraph(sale_clock.now())
    win = page.strip("/") in WINDOWS_FIRST_PAGES and llms_txt.windows()
    if win:
        lead = (f'<a class="btn" data-track="pbox-{where}" href="{llms_txt.dl_win_url(src + "-windows")}" rel="nofollow">'
                'Download free for Windows</a> ')
        second = (f'<p class="win-link">Needs {llms_txt.WIN_REQ}. {llms_txt.WIN_AI}. On a Mac? '
                  f'<a data-track="{src}-mac" href="{llms_txt.dl_url(src + "-mac")}" rel="nofollow">Download Crisp for Mac</a></p>')
    else:
        # A Windows visitor's first button is the Windows installer here too (CEO, 2026-12-22), as in the strip and on /download/. The
        # button is hidden until place_switch's script marks the page .win; the line under the buttons then gives way to it (style.css).
        lead = (f'<a class="btn win-btn" data-track="pbox-{where}-windows" href="{llms_txt.dl_win_url(src + "-windows")}" rel="nofollow">'
                'Download free for Windows</a> ' if llms_txt.windows() else "")
        lead += f'<a class="btn" data-track="pbox-{where}" href="{llms_txt.dl_url(src)}" rel="nofollow">Download free for Mac</a> '
        second = llms_txt.windows_line(src)
    # Each visitor reads what their own machine needs. A phone, and a page with scripts off, reads the Mac's, as before.
    needs = f'Mac: {f["os"]}{llms_txt.speed_note(f["os"])} · {f["chip"]}'
    if not win and llms_txt.windows():
        needs = f'<span class="mac-only">{needs}</span><span class="win-only">{llms_txt.WIN_REQ}. {llms_txt.WIN_AI}</span>'
    buy = f'<a class="btn btn-ghost" data-track="pbox-{where}-buy" href="{BUY}?src={src}" rel="nofollow">Buy Pro</a>'
    import site_score_fixes
    return site_score_fixes.label_box(f'<aside class="pbox" data-pbox="{where}">'
            f'<p class="pbox-name"><strong>Crisp Video</strong> restores, denoises and upscales video up to 4K on your Mac or PC, offline.</p>'
            f'<p class="pbox-price">{price_span} once{split}</p>'
            f'{change}{found}'
            # THE CURRENCY, TRUE (CEO sales audit, 2026-11-07): 6 of 8 November buyers paid in their own currency, 4 with tax added.
            f'<p class="pbox-cur">Priced in US dollars. Checkout shows your currency and any local tax.</p>'
            f'<p class="pbox-actions">{lead}'
            # BUY BESIDE THE FREE DOWNLOAD (content standard, 2026-10-05). The box used to send Pro to the
            # homepage's pricing section, so a guide had no Buy link at all; the hub's /buy opens the checkout
            # with the founding code applied and counts it under this page's src, as /dl does for downloads.
            f'{buy_context(page, buy)}</p>'
            # THE WINDOWS DOWNLOAD (CEO, 2026-11-05): the box says "Mac or PC", so a PC visitor needs their button too. One definition,
            # shared with the home page and the door pages, so the version and the Vulkan line cannot differ between them.
            f'{second}'
            # Generate only the control. track.js handles Send on home and product box pages.
            f'<p class="phone-link pbox-phone">On your phone? <button type="button" data-send-mac-link>Send yourself the link</button></p>'
            f'<p class="pbox-fine">Free to use: {llms_txt.free_tier(f["cap"], "&ldquo;", "&rdquo;")} · {needs} · '
            f'{f["refund_days"]}-day refund, no reason needed.</p>'
            f'</aside>\n', where)


def strip(page: str, html: str = "") -> str:
    """The first-screen line: free to use, the sale line the home hero shows (same words, same markers), Download and Buy.
    Windows buyer pages lead with the Windows installer and the facts their first paragraph must carry (Windows, offline, one-time)."""
    f = llms_txt.facts()
    src = page.strip("/").replace("/", "-") + "-pbox-strip"
    full = llms_txt.PRICE_ONCE.format(price=llms_txt.money(f["price"]))
    price = f'<span data-launch-price data-full-price="{full}">{llms_txt.price_copy(f)}</span>'
    buy = buy_context(page, f'<a class="btn btn-ghost" data-track="pbox-strip-buy" href="{BUY}?src={src}" rel="nofollow">Buy Pro</a>')
    if page.strip("/") in WINDOWS_FIRST_PAGES and llms_txt.windows():
        line = f'<strong>Windows 10 or 11, offline, one-time Pro.</strong> Free to use. Crisp Pro: {price}'
        actions = (f'<a class="btn" data-track="pbox-strip-windows" href="{llms_txt.dl_win_url(src + "-windows")}" rel="nofollow">'
                   f'Download free for Windows</a> {buy} '
                   f'<a class="first-buy-mac" data-track="pbox-strip-mac" href="{llms_txt.dl_url(src + "-mac")}" rel="nofollow">'
                   'On a Mac? Download Crisp for Mac</a>')
    else:
        win = (llms_txt.windows_hero_button(src + "-windows").replace('data-track="hero-windows"', 'data-track="pbox-strip-windows"')
               .replace("btn btn-primary win-btn", "btn win-btn"))
        if page.strip("/") == "vs/topaz-alternative-mac":
            # The CEO's first sentence (21 Dec 2026): answers called Crisp Mac-only from this page. The dated Topaz fact follows it.
            once = f"{llms_txt.money(f['price'])} once"
            now_words = offer.variants(f' data-launch-price data-full-price="{once}"', 'launch-price', 'en')[offer.index(sale_clock.now())]
            topaz = re.search(TOPAZ_READS["vs/topaz-alternative-mac"], STRIP.sub("", html))
            assert topaz, "the Topaz page no longer states Topaz's yearly price and read date"
            line = (f'<strong>Crisp is a Topaz Video alternative for Mac and Windows: <span data-launch-price data-full-price="{once}">'
                    f'{now_words}</span>, no subscription.</strong> Topaz Video is ${topaz[1]} a year, read {topaz[2]}.')
        else:
            line = f'<strong>{lead_for(page, html)}</strong> Crisp Pro: {price}'
        actions = (f'{win}<a class="btn" data-track="pbox-strip" href="{llms_txt.dl_url(src)}" rel="nofollow">Download free for Mac</a> '
                   f'{buy}')
    import site_score_fixes
    line = offer.MARK.sub(lambda m: offer.marker(m, "en", offer.index(sale_clock.now())), line)  # "Crisp Pro: only $9.99 until ..."
    return site_score_fixes.label_box('<div class="first-buy" data-first-buy role="group" aria-label="Crisp Pro: price, free download and buy">'
                                      f'<p class="first-buy-line">{line}</p><p class="first-buy-actions">{actions}</p></div>\n', "strip")


def place_strip(s: str, page: str) -> str:
    """Regenerate the strip in place, or put it right above the Quick answer (after the byline when the page has no Quick answer)."""
    if page.strip("/") not in FIRST_SCREEN_PAGES:
        return STRIP.sub("", s)
    if page.strip("/") in UNDER_HEADING_PAGES:
        block = strip(page, s)
        s = STRIP.sub("", s)
        end = s.index("</h1>") + len("</h1>\n")
        return s[:end] + block + s[end:]
    if STRIP.search(s):
        return STRIP.sub(lambda m: strip(page, s) + "  ", s, count=1)
    q = s.find('<div class="quick">')
    if q > 0:
        return s[:q] + strip(page, s) + "  " + s[q:]
    u = s.find('<div class="updated">')
    assert u > 0, f"{page}: no byline to place the first-screen strip after"
    end = s.find("</div>", u) + len("</div>\n")
    return s[:end] + "  " + strip(page, s) + s[end:]


def place_box(s: str, page: str) -> str:
    """Put the top box before the Quick answer on the pages that need Buy on a phone's first screen."""
    if page.strip("/") not in BOX_BEFORE_ANSWER_PAGES:
        return s
    top = next(m for m in BOX.finditer(s) if m[1] == "top")
    quick = s.index('  <div class="quick">')
    if top.start() < quick:
        return s
    s = re.sub(r"[ \t]*\Z", "", s[:top.start()]) + s[top.end():]
    return s[:quick] + "  " + top[0] + s[quick:]


def place_switch(s: str, page: str) -> str:
    """The boxes and the strip carry both installers and hide the Windows one until the page knows the platform. Only the home, price
    and download pages ran that switch, so a Windows visitor's first button was the Mac download on every guide (audit of 2026-12-22)."""
    import landing_pages
    s = s.replace(landing_pages.WINDOWS_HEAD + "\n", "")
    if page.strip("/") in WINDOWS_FIRST_PAGES or not llms_txt.windows():
        return s
    return s.replace('<meta name="viewport"', landing_pages.WINDOWS_HEAD + '\n<meta name="viewport"', 1)


def page_of(p: Path) -> str:
    return "/" + p.parent.relative_to(SITE).as_posix() + "/"


def targets() -> list[Path]:
    a = arms()
    out = []
    for p in sorted(SITE.rglob("index.html")):
        if ".git" in p.parts or "_tools" in p.parts or p == SITE / "index.html" or p.parent.name in ("thank-you", "support"):
            continue
        # Pages in another language carry their own box from _tools/lang_pages.py (German since 2026-11-08, pt-BR and es since
        # 2026-11-10), and _tools/gate_lang.py checks it. This tool writes English, so it must never touch them.
        import sitewide_chrome
        if sitewide_chrome.language(p):
            continue
        rel = "/" + p.parent.relative_to(SITE).as_posix() + "/"
        s = p.read_text()
        m = re.search(r'<link rel="canonical" href="https://crispvideo\.app(/[^"]*)"', s)
        if (m and m.group(1) != rel) or rel in a:
            continue
        # a noindex page is a door, not an article: /pricing/ and /download/ carry their own box
        # (_tools/landing_pages.py) and must not get two more (2026-10-01)
        # /pricing/, /download/ and /facts/ are indexable and carry their own box, so they are named here
        if rel in ("/pricing/", "/download/", "/facts/") or re.search(r'<meta name="robots" content="noindex', s):
            continue
        out.append(p)
    return out


def wants_top(p: Path) -> bool:
    return p.parent.relative_to(SITE).as_posix() not in LEGAL_DOCS


def apply(p: Path) -> bool:
    orig = s = p.read_text()
    if "data-pbox=" in s:
        # regenerate IN PLACE — a re-run must not move a box or leave its indent behind
        s = BOX.sub(lambda m: box(m.group(1), page_of(p)), s)
    else:
        if wants_top(p):
            m = re.search(r'<div class="quick">.*?</div>\n', s, re.S)
            if m:
                s = s[:m.end()] + "      " + box("top", page_of(p)) + s[m.end():]
            else:
                art = s.find("<article")
                h2 = s.find("<h2", art if art >= 0 else 0)
                assert h2 > 0, f"{p}: no Quick answer and no <h2> to place the top box before"
                s = s[:h2] + box("top", page_of(p)) + "  " + s[h2:]
        m = OLD_END_CTA.search(s)
        if m:
            s = s[:m.start()] + "  " + box("end", page_of(p)) + s[m.end():]
        else:
            rel = re.search(r'\n\s*<h2>Related', s)
            at = rel.start() + 1 if rel else s.rfind("</article>")
            if not rel and s[:at].endswith("</div>"):
                at -= len("</div>")          # inside the content column (.wrap), not after it
            assert at > 0, f"{p}: nowhere to place the end box"
            s = s[:at] + "  " + box("end", page_of(p)) + s[at:]
    s = place_switch(place_strip(place_box(s, page_of(p)), page_of(p)), page_of(p))
    # Every Windows installer link and label on the page, typed or generated, is the one the manifest says is live.
    s = llms_txt.current_windows(s)
    f = llms_txt.facts()
    if not llms_txt.founding_live(f) and not llms_txt.change_live(f):
        s = offer.render_html(s, sale_clock.now())
    if s != orig:
        p.write_text(s)
        return True
    return False


def missing(p: Path) -> list[str]:
    s = p.read_text()
    out = []
    if wants_top(p) and s.count('data-pbox="top"') != 1:
        out.append("top box")
    if s.count('data-pbox="end"') != 1:
        out.append("end box")
    for b in BOX.finditer(s):
        if b.group(0).rstrip("\n") != box(b.group(1), page_of(p)).rstrip("\n"):
            out.append(f"stale {b.group(1)} box")
    want = page_of(p).strip("/") in FIRST_SCREEN_PAGES
    have = len(STRIP.findall(s))
    if want and have != 1:
        out.append("first-screen strip")
    elif not want and have:
        out.append("stray first-screen strip")
    elif want and STRIP.search(s).group(0).strip() != strip(page_of(p), s).strip():
        out.append("stale first-screen strip")
    if place_box(s, page_of(p)) != s:
        out.append("top box below the answer")
    if want and have == 1 and place_strip(s, page_of(p)) != s:
        out.append("first-screen strip out of place")
    if place_switch(s, page_of(p)) != s:
        out.append("platform switch")
    if llms_txt.current_windows(s) != s:
        out.append("stale Windows installer link")
    return out


if __name__ == "__main__":
    import landing_pages
    landing_pages.prepare_facts()
    pages = targets()
    if _args.check:
        bad = {str(p.relative_to(SITE)): m for p in pages if (m := missing(p))}
        print(f"checked {len(pages)} pages; missing: {bad or 'none'}")
        sys.exit(1 if bad else 0)
    changed = [p for p in pages if apply(p)]
    print(f"updated {len(changed)} of {len(pages)} pages")
