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
NOT ON: the homepage (it IS the product page), /thank-you/, merge stubs that canonicalise elsewhere, and the
arms of a running experiment (~/ops/search/ARMS.md) — a box is new copy and new links on the arm.

Idempotent: a re-run replaces the boxes it wrote (data-pbox) with freshly generated ones.

    python3 _tools/product_box.py          # apply
    python3 _tools/product_box.py --check  # exit 1 if a page that should carry both boxes does not
"""
from __future__ import annotations

import html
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
)

OLD_END_CTA = re.compile(
    r'  <p><a class="btn" href="(?:https://crispvideo\.app)?/#download">Download Crisp for Mac</a>[^\n]*?</p>\n')
BOX = re.compile(r'<aside class="pbox" data-pbox="(top|end)">.*?</aside>\n?', re.S)
# The two hand-written Windows buyer pages also carry one in-body Download link of their own. Its installer URL was typed, so
# the 1.0.2355 release left it a version behind the boxes (CEO, 2026-12-17). It is now read from the Windows manifest through
# llms_txt.dl_win_url, the same way the boxes are, so every Windows release (scripts/windows_release.py runs this tool) moves it.
BODY_WINDOWS_PAGES = ("vs/topaz-alternative-windows", "how-to/restore-vhs-tapes-with-ai-windows")
BODY_WINDOWS_LINK = re.compile(r'(<a href=")[^"]*(" data-track="windows-download" rel="nofollow">)')


def body_windows_link(p: Path, s: str) -> str:
    rel = p.parent.relative_to(SITE).as_posix()
    if rel not in BODY_WINDOWS_PAGES:
        return s
    url = llms_txt.dl_win_url(rel.replace("/", "-") + "-windows")
    if not url:
        return s
    return BODY_WINDOWS_LINK.sub(lambda m: m.group(1) + html.escape(url, quote=True) + m.group(2), s)


def arms() -> set[str]:
    if not ARMS_FILE.is_file():
        raise SystemExit("product_box: ~/ops/search/ARMS.md is missing — refusing to guess which pages are experiment arms")
    return {m.group(1) for m in re.finditer(r"^crispvideo\.app \| (/\S+/) \|", ARMS_FILE.read_text(), re.M)}


#: Crisp's Buy route redirects to the hub with a 302 and keeps the page's src value.
BUY = "https://crispvideo.app/buy/crisp"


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
        lead = f'<a class="btn" data-track="pbox-{where}" href="{llms_txt.dl_url(src)}" rel="nofollow">Download free for Mac</a> '
        second = llms_txt.windows_line(src)
    return (f'<aside class="pbox" data-pbox="{where}">'
            f'<p class="pbox-name"><strong>Crisp Video</strong> restores, denoises and upscales video up to 4K on your Mac or PC, offline.</p>'
            f'<p class="pbox-price">{price_span} once{split}</p>'
            f'{change}{found}'
            # THE CURRENCY, TRUE (CEO sales audit, 2026-11-07): 6 of 8 November buyers paid in their own currency, 4 with tax added.
            f'<p class="pbox-cur">Priced in US dollars. Checkout shows your currency and any local tax.</p>'
            f'<p class="pbox-actions">{lead}'
            # BUY BESIDE THE FREE DOWNLOAD (content standard, 2026-10-05). The box used to send Pro to the
            # homepage's pricing section, so a guide had no Buy link at all; the hub's /buy opens the checkout
            # with the founding code applied and counts it under this page's src, as /dl does for downloads.
            f'<a class="btn btn-ghost" data-track="pbox-{where}-buy" href="{BUY}?src={src}" rel="nofollow">Buy Pro</a></p>'
            # THE WINDOWS DOWNLOAD (CEO, 2026-11-05): the box says "Mac or PC", so a PC visitor needs their button too. One definition,
            # shared with the home page and the door pages, so the version and the Vulkan line cannot differ between them.
            f'{second}'
            # Generate only the control. track.js handles Send on home and product box pages.
            f'<p class="phone-link pbox-phone">On your phone? <button type="button" data-send-mac-link>Send yourself the link</button></p>'
            f'<p class="pbox-fine">Free to use: {llms_txt.free_tier(f["cap"], "&ldquo;", "&rdquo;")} · Mac: {f["os"]}{llms_txt.speed_note(f["os"])} · '
            f'{f["chip"]} · {f["refund_days"]}-day refund, no reason needed.</p>'
            f'</aside>\n')


def page_of(p: Path) -> str:
    return "/" + p.parent.relative_to(SITE).as_posix() + "/"


def targets() -> list[Path]:
    a = arms()
    out = []
    for p in sorted(SITE.rglob("index.html")):
        if ".git" in p.parts or "_tools" in p.parts or p == SITE / "index.html" or p.parent.name == "thank-you":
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
        if re.search(r'<meta name="robots" content="noindex', s):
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
        s = body_windows_link(p, s)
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
    if body_windows_link(p, s) != s:
        out.append("stale Windows link")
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
