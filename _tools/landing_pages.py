"""The addresses people guess — /pricing/, /download/ and any 404 — lead somewhere that sells.

CEO order, 2026-10-01, before the Product Hunt launch: crispvideo.app/pricing/ and /download/ answered 404,
and the 404 page offered one "Back to Crisp" button, no price, no Download, no Buy. A visitor, or an AI
assistant citing crispvideo.app/pricing, landed on a dead end. Outlier fixed the same thing on 09-29.

  /pricing/ and /download/  small real pages: noindex (they are doors, not search results), a self canonical,
                            one heading and one box — the price with its four-payment split, the founding
                            line, Download through the hub's /dl/crisp and Buy through its /buy/crisp (which
                            applies the founding code), the requirements and the refund window.
  404.html                  keeps its line and gains the same box (src=404).

EVERY FIGURE IS READ, NOT TYPED: llms_txt.facts() (the reader llms.txt and the in-article boxes use) for the
price, the founding offer, pay-in-four, macOS, chip and refund window; llms_txt.dl_url for the download; the
homepage's own CRISP_BUY_VIA for Buy. The analytics/pixel line comes from new_pages.HEAD and the referral
snippet from 404.html's head, so neither is typed twice. Not in the sitemap (noindex) — the page-finding test
exempts both with this reason. product_box.py skips noindex pages.

    python3 _tools/landing_pages.py          # write the English pages, then the German doors and boxes
    python3 _tools/landing_pages.py --check  # exit 1 if any managed English or German output differs
    python3 _tools/landing_pages.py --selftest  # offline template checks; no pages written
"""
from __future__ import annotations

import re
import json
from decimal import Decimal
import sys
from pathlib import Path
from textwrap import indent


def _parse_args(argv=None):
    from _writer_args import flags

    return flags("--check", "--selftest", argv=argv)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    _args = _parse_args()

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sale_clock
import llms_txt  # noqa: E402
import sitewide_chrome  # noqa: E402

SITE = Path(__file__).resolve().parents[1]
BOX = re.compile(r'<aside class="pbox" data-landing-box>.*?</aside>\n?', re.S)
WINDOWS_HEAD = """<script>document.documentElement.classList.add('js');
(function (n) { var u = n.userAgent || ''; if (/iPhone|iPad|iPod|Android|Mobi/i.test(u) || (/Macintosh/.test(u) && n.maxTouchPoints > 1)) document.documentElement.classList.add('handheld');
  else if (/Windows NT/.test(u)) document.documentElement.classList.add('win'); })(navigator);</script>"""

# Pricing and Download use the same platform classes as Home. The other doors
# and guide generators still use WINDOWS_HEAD for their Windows-first controls.
BUYER_PLATFORM_HEAD = """<script>document.documentElement.classList.add('js');
(function (n) { var u = n.userAgent || ''; if (/iPhone|iPad|iPod|Android|Mobi/i.test(u) || (/Macintosh/.test(u) && n.maxTouchPoints > 1)) document.documentElement.classList.add('handheld');
  else if (/Windows NT/.test(u) || n.userAgentData?.platform === 'Windows') document.documentElement.classList.add('win');
  else if (/Macintosh/.test(u) || n.userAgentData?.platform === 'macOS') document.documentElement.classList.add('mac'); })(navigator);</script>"""


NOINDEX = '<meta name="robots" content="noindex, follow">\n'
#: the English doors a search engine may index (CEO, 2026-12-21); /w/, /restored/ and every other door stay hidden
OPEN_DOORS = ("download", "pricing")
BUYER_BOX_SOURCES = ("download-page", "pricing-page")
#: the plain facts page, for buyers and AI assistants: indexable, English only, not a door (no translations, no hreflang)
FACTS_SLUG = "facts"
FACTS_TITLE = "Crisp Video facts: price, requirements and formats"
FACTS_DESC = ("Plain facts about Crisp Video: what it does, Mac and Windows requirements, file types, free version, license, "
              "refunds and what goes online.")
FACTS_PUBLISHED = "2026-12-22"


def door_is_open(english: str, words) -> bool:
    """Whether a language's copy of a door is indexable. Translated pricing pages stay hidden; a translated download page is
    open when its strings module says so."""
    return english == "/download/" and bool(getattr(words, "DOWNLOAD_INDEXABLE", False))


def buy_base() -> str:
    m = re.search(r'var CRISP_BUY_VIA = "([^"]+)";', (SITE / "index.html").read_text())
    if not m:
        raise SystemExit("landing_pages: the homepage no longer declares CRISP_BUY_VIA — read the Buy link from there")
    return m.group(1)


# The former founding offer is retained for historical renders. Current prices
# come from the site offer. Text-only route fixtures have no sale script.
BUNDLE_URL = "https://kerr-affiliate-hub.kerrco.workers.dev/buy/bundle"
BUNDLE_FOUNDING_USD = Decimal("34.99")
BUNDLE_FOUNDING_ENDS = json.loads(Path(__file__).with_name("december_prices.json").read_text())["sale"]["ends"]
if sitewide_chrome.SALE_FILE.is_file():
    import offer
    BUNDLE_USD = offer.bundle_amount(offer.TIMES[0])
    BUNDLE_FULL = offer.bundle_text(offer.TIMES[0])
    BUNDLE_PRICE = f'<span data-bundle-price data-full-price="{BUNDLE_FULL}">{BUNDLE_FULL}</span>.'
BUNDLE_LEAD = "Or all three apps, Crisp, Check Engine SEO and Outlier, "
BUNDLE_ACTION = " Get the bundle."


def bundle_facts() -> dict:
    return {"product": "bundle", "price": BUNDLE_USD, "now": BUNDLE_FOUNDING_USD, "ends": BUNDLE_FOUNDING_ENDS}


def bundle_copy() -> str:
    import offer
    if llms_txt.founding_live(bundle_facts()):
        return llms_txt.price_copy(bundle_facts())
    return offer.bundle_text(sale_clock.now()) + "."


def prepare_facts() -> None:
    """A site-only worktree still reads the app's facts from the main checkout."""
    gitfile = SITE / ".git"
    if not llms_txt.ENGINE.is_file() and gitfile.is_file():
        gitdir = (SITE / gitfile.read_text().strip().removeprefix("gitdir: ")).resolve()
        common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
        engine = common.parent.parent / "backend" / "crisp_engine" / "entitlement.py"
        if engine.is_file():
            llms_txt.ENGINE = engine


PRICING_PROOF_ASSETS = (
    "assets/crisp-home/cats-eye-before.jpg",
    "assets/crisp-home/cats-eye-after-small.jpg",
    "assets/crisp-home/cats-eye-after.jpg",
)


def pricing_proof() -> str:
    from picture_address import address

    before, small, after = map(address, PRICING_PROOF_ASSETS)
    return f"""<figure class="pricing-proof">
  <div class="pricing-proof-pair">
    <div><img src="/{before}" width="640" height="720" alt="Before: a cat’s eye in a tiny photo, blocky and blurred">
      <span aria-hidden="true">Before: small photo</span></div>
    <div><img src="/{after}" srcset="/{small} 640w, /{after} 960w" sizes="(min-width: 760px) 9.5rem, (max-width: 519px) and (max-height: 680px) 5.5rem, 6.5rem" width="960" height="1080" alt="After Photo Max: the same cat’s eye with a clear iris and fine fur">
      <span aria-hidden="true">After: Photo Max</span></div>
  </div>
  <figcaption>We shrank this photo to 80 pixels at low quality, then ran it through Photo Max twice (Pro, on Mac). <a href="https://commons.wikimedia.org/wiki/File:Cat_resting_on_a_couch_(Unsplash).jpg" rel="nofollow">Cat by Erik-Jan Leusink, CC0</a>.</figcaption>
</figure>
"""


# Keep the controls still while web fonts load. The export line needs the
# compact layout on Download too, where the installer comes before Buy.
PURCHASE_STYLE = """
.pbox .pbox-export-limit { flex: 0 0 100%; font-size: 1em; line-height: 1.3; }
.mac [data-purchase-requirements] .pc-requirements { display: none; }
nav, h1, [data-landing-box] { --head: system-ui, sans-serif; font-family: var(--head); }
@media (max-width: 519px) {
  h1 { font-size: 1.5rem; line-height: 1.1; margin: .55rem 0 .65rem; }
  .pbox[data-landing-box] { margin-top: .65rem; padding: .65rem .75rem; }
  .pbox .pbox-name { line-height: 1.25; margin-bottom: .4rem; }
  .pbox .pbox-actions { margin: .45rem 0; gap: .45rem; }
  .pbox .pbox-actions .btn { min-width: 0; max-width: 100%; line-height: 1.25; min-height: 44px; padding: .55rem .8rem; }
}
"""

PRICING_STYLE = PURCHASE_STYLE + """
article .pricing-proof { margin: 0 0 .45rem; animation: none; }
.pricing-proof-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 2px; width: min(100%, 13rem); }
.pricing-proof-pair > div { position: relative; }
.pricing-proof-pair img { width: 100%; aspect-ratio: 8 / 9; border-radius: 0; }
.pricing-proof-pair span { position: absolute; inset: auto 0 0; background: rgba(0,0,0,.8); color: var(--white);
  font-size: .68rem; line-height: 1.2; text-align: center; padding: .2rem 0; }
.pricing-proof figcaption { font-size: .75rem; line-height: 1.3; color: var(--grey); margin: .25rem 0 0; }
.pricing-offer .pbox-cur { margin: .45rem 0; }
@media (min-width: 760px) {
  [data-landing-box] { display: grid; grid-template-columns: minmax(0, 1fr) 19rem; align-items: start; column-gap: 1.25rem; }
  [data-landing-box] > * { grid-column: 1 / -1; }
  [data-landing-box] > .pricing-proof { grid-column: 2; grid-row: 2; }
  [data-landing-box] > .pricing-offer { grid-column: 1; grid-row: 2; }
  .pricing-proof-pair { width: 100%; }
}
@media (max-width: 519px) and (max-height: 680px) {
  article .pricing-proof { display: grid; grid-template-columns: min(11rem, 60%) minmax(0, 1fr);
    gap: .45rem; align-items: center; }
  .pricing-proof figcaption { margin: 0; font-size: .7rem; line-height: 1.25; }
}
"""


def purchase_requirements(f: dict, windows: bool, *, link: bool) -> str:
    mac = (f'Mac with {f["chip"]} and {f["os"]}. Optional Max model pack download on Mac: '
           f'about {MAX_PACK_DOWNLOAD}. Video Max needs a Mac with at least {VIDEO_MAX_MEMORY} of memory. ')
    if windows:
        mac = f'<span class="mac-only">{mac}</span>'
    pc = f'<span class="pc-requirements">{llms_txt.WIN_REQ}. </span>' if windows else ""
    graphics = f'<span class="pc-requirements"> {llms_txt.WIN_AI}.</span>' if windows else ""
    full = ' <a href="/download/">Full requirements</a>.' if link else ""
    return (f'<p class="pbox-fine" data-purchase-requirements>'
            f'{mac}{pc}Allow {llms_txt.DISK_FREE}.{graphics}{full}</p>')


def box(src: str, buy_first: bool, platform_swap: bool = False, *, sale_offer: bool = False) -> str:
    import offer
    f = llms_txt.facts()
    m, q = llms_txt.money, llms_txt.quarter
    p, now = f["price"], f["now"]
    live = llms_txt.founding_live(f)
    amount = llms_txt.current_amount(f)
    price_attrs = f' data-launch-price data-full-price="{m(p)}"'
    price_span = f'<span class="pbox-amt"{price_attrs}>{m(amount)}</span>'
    split = f'<span class="pbox-split"> · or 4 × {m(q(amount))}</span>' if llms_txt.bnpl_on(f, amount) else ""
    dl = (f'<a class="btn{"" if not buy_first else " btn-ghost"}" data-track="{src}" '
          f'href="{llms_txt.dl_url(src)}" rel="nofollow">Download free for Mac</a>')
    buy_label = "Buy Crisp Pro"
    if sale_offer:
        buy_label = f'<span>{buy_label}<span data-sale-offer hidden></span></span>'
    buy = (f'<a class="btn{" btn-ghost" if not buy_first else ""}" data-crisp-checkout data-track="{src}-buy" '
           f'href="{buy_base()}?src={src}" rel="nofollow">{buy_label}</a>')
    win = platform_swap and bool(llms_txt.windows())
    disk = f" · {llms_txt.DISK_FREE}" if src == "pricing-page" else ""
    win_dl = (f'<a class="btn win-btn" data-track="{src}-windows" '
              f'href="{llms_txt.dl_win_url(src + "-windows")}" rel="nofollow">Download free for Windows</a> ') if win else ""
    win_fine = (f'<p class="pbox-fine fine-win">Free to use: {llms_txt.free_tier(f["cap"], "&ldquo;", "&rdquo;")} · '
                f'{llms_txt.WIN_REQ}{disk}. {llms_txt.WIN_AI} · '
                f'{f["refund_days"]}-day refund, no reason needed. '
                f'Also on the <a href="{llms_txt.MS_STORE}" data-track="{src}-ms-store" rel="nofollow">Microsoft Store</a>.</p>') if win else ""
    found = (f'<p class="pbox-found">{llms_txt.price_copy(f)} '
             'The Buy button applies the sale price.</p>') if live else ""
    note = llms_txt.change_note(f)
    change = f'<p class="pbox-change">{note}</p>' if note else ""
    if not live and not note and not f.get("change"):
        change = offer.paragraph(sale_clock.now())
    # "Sale ends in 1 day 16 hours", right under the price (CEO, 2026-12-23). offer.py's script fills it; without the script it is not there.
    left = ('<div data-sale-countdown hidden style="margin:.1rem 0 .3rem;font-size:.9rem;font-weight:600;color:var(--white)"></div>'
            if src == "pricing-page" else "")
    export_limit = ""
    buyer_page = src in BUYER_BOX_SOURCES
    if buyer_page:
        export_limit = (f'<span class="pbox-export-limit">Free saves up to {f["cap"]} seconds of upscaled video, '
                        'with a small mark. Pro saves the whole video, no mark.</span> ')
    actions = f'{win_dl}{export_limit}{buy} {dl}' if buy_first else f'{win_dl}{dl} {export_limit}{buy}'
    action_row = f'<p class="pbox-actions">{actions}</p>'
    currency = '<p class="pbox-cur">Priced in US dollars. Checkout shows your currency and any local tax.</p>'
    purchase = f'<p class="pbox-price">{price_span} once{split}</p>{left}{change}{found}'
    requirements = purchase_requirements(f, win, link=src == "pricing-page") if buyer_page else ""
    if src == "pricing-page":
        purchase = f'\n{pricing_proof()}<div class="pricing-offer">{purchase}{action_row}{requirements}{currency}</div>\n'
    else:
        purchase += currency + action_row + requirements
    return (f'<aside class="pbox" data-landing-box>'
            f'<p class="pbox-name"><strong>Crisp Video</strong> restores, denoises and upscales video up to 4K on your Mac or PC, offline.</p>'
            f'{purchase}'
            f'{windows_line(src)}'
            f'<p class="pbox-fine{" mac-only" if win else ""}">Free to use: {llms_txt.free_tier(f["cap"], "&ldquo;", "&rdquo;")} · {f["os"]}{llms_txt.speed_note(f["os"])} · '
            f'{f["chip"]}{disk} · {f["refund_days"]}-day refund, no reason needed.</p>'
            f'{win_fine}'
            f'</aside>\n')


def _analytics_line() -> str:
    import new_pages
    line = next(l for l in new_pages.HEAD.splitlines() if "https://stats.kerrandcompanyholdings.com/js/pa-yP2PMbAAPWj11hXX05VXd.js" in l)
    return line.replace("{{", "{").replace("}}", "}")


def _referral_line() -> str:
    m = re.search(r"<!-- affiliate-hub:begin -->.*?<!-- affiliate-hub:end -->", (SITE / "404.html").read_text())
    if not m:
        raise SystemExit("landing_pages: 404.html lost the referral snippet line it is read from")
    return m.group(0)


# Facts that left the home page's first screen (CEO, 2026-12-21) and are not in the lists above them.
PRICING_FACTS = (
    "  <p>The free download is about 107 MB, with no email or account, and free exports are real files, not previews. "
    "Your license key arrives by email right after you pay and works on up to 3 computers.</p>\n"
    "  <p>Just bought one of our apps? Its thank-you page shows an owner code for your second, good for 60 days. "
    "During a sale you pay whichever price is lower.</p>\n")


#: WHAT THE ALTERNATIVES CHARGE (CEO, 2026-12-22): asked for a one-time-purchase Topaz alternative, ChatGPT quotes the rivals' own buy
#: pages. Prices only, no claims about quality. Each was read on the maker's own page; the saved pages, their checksums and what was
#: left out are in ~/ops/research/articles/data-2026-12-22/pricing-page-rivals/. Read them again before changing the date.
RIVAL_PRICES = (
    '  <h2>What other video upscalers charge</h2>\n'
    '  <div class="cmp-wrap"><table aria-label="What other video upscalers charge">\n'
    '    <thead><tr><th scope="col">App</th><th scope="col">Pay once</th><th scope="col">Pay every year</th></tr></thead>\n'
    '    <tbody>\n'
    '      <tr><th scope="row">Topaz Video</th><td>Not listed</td><td>$299</td></tr>\n'
    '      <tr><th scope="row">AVCLabs Video Enhancer AI</th><td>$149.90 on sale, regular $299.90, 1 computer</td><td>$95.96 on sale, regular $119.95, 1 computer</td></tr>\n'
    '      <tr><th scope="row">Aiarty Video Enhancer</th><td>$149 on sale, regular $235, 3 computers</td><td>$79 on sale, regular $99, 1 computer</td></tr>\n'
    '      <tr><th scope="row">VideoProc Converter AI</th><td>$54.95 on sale, regular $89.95, 1 computer</td><td>$34.95 on sale, regular $59.95, 3 computers</td></tr>\n'
    '    </tbody>\n'
    '  </table></div>\n'
    '  <p class="price-receipts">US dollars, read on each maker&rsquo;s own page on 22 December 2026: '
    '<a href="https://www.topazlabs.com/pricing" rel="nofollow">Topaz Video</a>, '
    '<a href="https://www.avclabs.com/purchase-video-enhancer-ai.html" rel="nofollow">AVCLabs Video Enhancer AI</a>, '
    '<a href="https://www.aiarty.com/ai-video-enhancer/buy.htm" rel="nofollow">Aiarty Video Enhancer</a>, '
    '<a href="https://www.videoproc.com/video-converting-software/buy.htm" rel="nofollow">VideoProc Converter AI</a>.</p>\n')


def pricing_questions(f: dict) -> str:
    updates = f["updates"].replace(" included", " is included")
    asked = (
        ("Is Crisp a subscription?", "No. Crisp Pro is a one-time purchase. There is no monthly or yearly plan."),
        ("How many computers can I use it on?", "Up to 3 at a time, Mac or Windows, on one license key."),
        ("Do I pay for updates?", f"No. {updates[0].upper() + updates[1:]}."),
        ("Does it work offline?", "Yes. After you activate a computer once, Crisp works offline on it, and your videos never leave it."),
        ("What if it doesn&rsquo;t work for me?",
         "Ask within 30 days and you get your money back, no reason needed. Email support@crispvideo.app from the address you paid with."),
    )
    return "  <h2>Crisp pricing questions</h2>\n" + "".join(f"  <h3>{q}</h3>\n  <p>{a}</p>\n" for q, a in asked)


# The Free versus Pro lists keep Max to one plain line (CEO, 2026-11-20, from Quality Desk's stranger walk: "48 GB of memory"
# on the main path made ordinary Mac owners think Pro would not fit). What Max needs lives here, with the other requirements.
MAX_PACK_DOWNLOAD = "4.6 GB"
VIDEO_MAX_MEMORY = "48 GB"
MAX_NEEDS = (
    '  <h2 id="max">What Max needs (Pro, Mac only)</h2>\n'
    f"  <p>{llms_txt.MAX_STATUS} Max needs "
    f"a one-time model pack of about {MAX_PACK_DOWNLOAD}, and for video a Mac "
    f"with {VIDEO_MAX_MEMORY} of memory or more. Everything else in Crisp runs on any Mac that meets the requirements at the top of this page.</p>\n")


def macos_speed_section(os_line: str) -> str:
    """The download page says plainly what changes below macOS 15 (CEO, 2026-10-20). Empty when the floor is 15+."""
    m = re.search(r"macOS\s+(\d+)", os_line or "")
    if not m or int(m.group(1)) >= 15:
        return ""
    v = m.group(1)
    return (f'''  <h2 id="macos-speed">How fast it runs on your macOS</h2>
  <p>Crisp is built for macOS {v} and tested on macOS {v} and 26. Which upscaler it uses depends on your macOS:</p>
  <ul>
    <li><strong>macOS 15 Sequoia or later:</strong> Core ML, on your Mac's GPU. Full speed.</li>
    <li><strong>macOS {v}:</strong> a different upscaler, Crisp's ncnn engine, also on your Mac's GPU. Upscaling takes
      about 1.5 times as long.</li>
  </ul>
  <p>The picture comes out the same either way; only the wait changes.</p>
  <p class="muted">Measured on a Mac Studio (M1 Ultra) in October 2026: a 3-second clip doubled to 720p took 3.4 seconds with
    Core ML and 5.0 seconds with the ncnn upscaler that macOS {v} uses, both timed on the same newer macOS.</p>
''')


def alternates(slug: str) -> str:
    """Link only to doors owned by a strings module, present on disk and open to search.

    An hreflang may only name an indexable page that returns it (RULES 112; 93ec7794 lost this on 20 December). The translated
    price pages are hidden, so /pricing/ has no set at all."""
    if slug not in OPEN_DOORS:
        return ""
    import importlib

    english = f"/{slug}/"
    translations = []
    for path in sorted(Path(__file__).parent.glob("strings_*.py")):
        lang = path.stem.removeprefix("strings_").replace("_", "-")
        # Use the chrome's ownership rule before loading a language module.
        if sitewide_chrome.language(SITE / lang / "index.html") != lang:
            continue
        # the module this loop found, loaded from where it was found (lang_pages.load_words resolves beside lang_pages.__file__,
        # which gate_lang's selftest points at a temporary folder; that made the German selftest fail on 10 Nov)
        words = importlib.import_module(path.stem)
        route = dict(words.ROUTES).get(english)
        if route and door_is_open(english, words) and (SITE / route.lstrip("/") / "index.html").is_file():
            translations.append((getattr(words, "HREFLANG", lang), route))
    # a price page alone is not a language set; the download page keeps naming itself when no translation is on disk
    if not translations and slug == "pricing":
        return ""
    # Preserve the established German-only output, including its line order.
    routes = (translations + [("en", english)] if len(translations) == 1
              else [("en", english)] + translations)
    routes.append(("x-default", english))
    return "".join(f'<link rel="alternate" hreflang="{lang}" href="{llms_txt.BASE}{route}">\n'
                   for lang, route in routes)


def facts_dates() -> tuple[str, str]:
    """The facts page's published and last-updated days. page_dates.py moves the second from git history, so it is read back from
    the page on disk and this generator never undoes it."""
    path = SITE / FACTS_SLUG / "index.html"
    found = re.search(r'"dateModified":\s*"([0-9-]+)"', path.read_text()) if path.is_file() else None
    return FACTS_PUBLISHED, found.group(1) if found else FACTS_PUBLISHED


def facts_head() -> str:
    import byline
    published, modified = facts_dates()
    data = {"@context": "https://schema.org", "@type": "Article", "headline": "Crisp Video facts", "author": byline.AUTHOR,
            "datePublished": published, "dateModified": modified}
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "</script>\n"


def facts_body(f: dict) -> str:
    """The table and the questions. Every changing figure is read (price, systems, free limit, seats, refund days). The file types
    are the app's own lists (ui/src/app.js VIDEO_EXTS and IMAGE_EXTS), the export formats its export pickers, and what goes
    online is the privacy page's list."""
    disk = llms_txt.DISK_FREE[0].upper() + llms_txt.DISK_FREE[1:]
    free = llms_txt.free_tier(f["cap"], "&ldquo;", "&rdquo;")
    rows = (
        ("What it does", "Restores, denoises and upscales video up to 4K on your own computer, then lets you edit it on a "
                         "timeline. On a Mac it also upscales photos."),
        ("Maker", "Matthew Kerr, Kerr &amp; Company LLC, Grand Rapids, Michigan."),
        ("Mac", f'{f["os"]}, {f["chip"]}.'),
        ("Windows", f"{llms_txt.WIN_REQ}."),
        ("Windows graphics", f"{llms_txt.WIN_AI}."),
        ("Disk space", f"{disk}."),
        ("Max quality (Mac, in Pro)", "A one-time download of about 4.6 GB. Photo Max needs 16 GB of memory or more. "
                                      "Video Max needs 48 GB or more."),
        ("Video files it opens", "MP4, MOV, M4V, MKV, AVI, WebM, MPG, MPEG, MPEG4, WMV, FLV, TS, MTS, M2TS, M2T, 3GP, OGV, "
                                 "VOB, VRO, MOD, TOD, DV and DIF."),
        ("Photo files it opens", "On a Mac: JPG, JPEG, PNG, WebP, BMP, TIF, TIFF, HEIC, HEIF and AVIF."),
        ("Video it exports", "MP4, MOV or MKV. On a Mac: H.265 (HEVC), H.265 10-bit, H.264, AV1 or ProRes 422 (LT, 422, HQ). "
                             "ProRes is saved as MOV. On Windows: H.264 by default."),
        ("Other exports", "GIF, a still frame, or the sound alone (MP3, M4A, WAV, AIFF, FLAC, ALAC, Opus, OGG or WMA)."),
        ("Photo exports", "On a Mac: PNG, JPEG, BMP and TIFF photos keep their format. HEIC, WebP and AVIF photos are saved "
                          "as PNG."),
        ("Video upscaling", "Up to 4K."),
        ("Free version", f"Free, with no account: {free}."),
        ("License", f'Paid once. One key covers up to {f["macs"]} computers at a time, Mac or Windows. '
                    f'{f["updates"][0].upper() + f["updates"][1:].replace(" included", " is included")}.'),
        ("Price", llms_txt.price_markup(f)),
        ("Refunds", f'If Crisp does not work for you, email us within {f["refund_days"]} days of purchase and we will refund '
                    f'you. You do not need to give a reason. <a href="{llms_txt.BASE}/legal/refunds/">Refund policy</a>.'),
        ("Stays on your computer", "Your videos and photos. Crisp processes them on your computer and never uploads them."),
        ("Goes online", "License activation and a check about once a week (Pro), update checks and downloads, a price check on a "
                        "copy that is not Pro, up to six anonymous counts sent once each, and on a Mac the optional Max download. "
                        "On Windows the installer downloads Microsoft&rsquo;s WebView2 if the PC does not have it. "
                        "On Windows, Microsoft&rsquo;s WebView2, which draws the window, can also contact Microsoft on its own. "
                        f'<a href="{llms_txt.BASE}/legal/privacy/">Privacy policy</a>.'),
    )
    asked = (
        ("Is Crisp Video a subscription?", "No. You pay once for Crisp Pro. There is no monthly or yearly plan."),
        ("Does Crisp upload my videos?", "No. Crisp processes your videos and photos on your computer and never uploads them."),
        ("Will Crisp run on my computer?",
         f'It runs on a Mac with {f["os"]} and {f["chip"]}, and on {llms_txt.WIN_REQ}.'),
        ("Can Crisp open old camcorder and tape files?",
         "Yes. It opens DV, VOB, MOD, TOD, MTS and M2TS files, as well as MP4, MOV, MKV and AVI."),
    )
    return ('  <h2>Crisp Video at a glance</h2>\n'
            '  <div class="cmp-wrap"><table aria-label="Crisp Video facts">\n    <tbody>\n'
            + "".join(f'      <tr><th scope="row">{name}</th><td>{value}</td></tr>\n' for name, value in rows)
            + '    </tbody>\n  </table></div>\n'
            + "  <h2>Questions buyers ask</h2>\n" + "".join(f"  <h3>{q}</h3>\n  <p>{a}</p>\n" for q, a in asked))


def page(slug: str, title: str, desc: str, h1: str, lede: str, src: str, buy_first: bool, extra: str = "",
         *, show_maker: bool = False, inline_style: str = "", byline_line: str = "", head_data: str = "") -> str:
    url = f"{llms_txt.BASE}/{slug}/"
    maker_line = ('  <p class="lede">I&rsquo;m Matthew Kerr, and I make Crisp in Grand Rapids, Michigan.</p>\n'
                  if show_maker else "")
    bar = sitewide_chrome.founding_tag()
    if bar:
        bar += "\n"
    style = f"<style>{inline_style}</style>\n" if inline_style else ""
    # the two buying doors point at help; the translations replace this whole paragraph, so it stays English only
    help_line = (f' For help with keys, refunds or a problem, see <a href="{llms_txt.BASE}/support/">Crisp support</a>.'
                 if slug in ("download", "pricing") else "")
    # The price and download pages put the box, with Crisp's Buy, straight after the heading, so a phone shows it on the first
    # screen and before the bundle link (buying-path audit, 2026-12-22). The other doors explain the mark first.
    # the facts page ends on its last answer, so the FAQ data does not take a sentence that is not part of that answer
    closing = "" if slug == FACTS_SLUG else (
        f'  <p>Everything Pro adds, the licence terms and the answers to the usual questions are on the <a href="{llms_txt.BASE}/#buy">home page</a>.{help_line}</p>\n')
    intro = f'  <p class="lede">{lede}</p>\n{byline_line}{maker_line}'
    buy_box = f'  {box(src, buy_first, platform_swap=True, sale_offer=(src == "pricing-page"))}'
    top = buy_box + intro if slug in OPEN_DOORS else intro + buy_box
    platform_head = BUYER_PLATFORM_HEAD if src in BUYER_BOX_SOURCES else WINDOWS_HEAD
    return sitewide_chrome.add_sale_bar(f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
{platform_head if llms_txt.windows() else ""}
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="msvalidate.01" content="34D102FD9C044A2BDA597B176842725B" />
<title>{title}</title>
<meta property="og:title" content="{title}">
<meta name="twitter:title" content="{title}">
<link rel="icon" href="/favicon.ico" sizes="32x32"><link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="description" content="{desc}">
{"" if slug in OPEN_DOORS or slug == FACTS_SLUG else NOINDEX}<meta name="theme-color" content="#060810">
<link rel="canonical" href="{url}">
{alternates(slug)}<link rel="stylesheet" href="/style.css">
{_analytics_line()}
{_referral_line()}{(llms_txt.offer_schema(llms_txt.facts()) + chr(10)) if slug == "pricing" else ""}{head_data}{style}</head>
<body>
{bar}<!-- Generated by _tools/landing_pages.py. Edit that, not this file. -->
<nav><div class="wrap nav-inner">
  <a class="nav-brand" href="{llms_txt.BASE}/"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M4 8V5a1 1 0 0 1 1-1h3M16 4h3a1 1 0 0 1 1 1v3M20 16v3a1 1 0 0 1-1 1h-3M8 20H5a1 1 0 0 1-1-1v-3"/><circle cx="12" cy="12" r="3.2"/></svg> Crisp Video</a>
  <a class="btn" data-track="nav-download" href="{llms_txt.BASE}/download/">Download</a>
</div></nav>

<article><div class="wrap">
  <h1>{h1}</h1>
{top}{extra}{closing}</div></article>

<footer><div class="wrap">
  <p>&#9670; <strong style="color:var(--text-mid)">Crisp</strong>: offline AI video &amp; photo upscaler and auto-editor for Mac, and a video upscaler and editor for Windows. <a href="{llms_txt.BASE}/">crispvideo.app</a> &middot; <a href="{llms_txt.BASE}/about/">About</a></p>
  {sitewide_chrome.KCO}
</div></footer>
{sitewide_chrome.TRACK}
</body>
</html>
""")


def pages() -> dict[Path, str]:
    import offer
    f = llms_txt.facts()
    m = llms_txt.money
    bundle = bundle_facts()
    founding_bundle = llms_txt.founding_live(bundle)
    bundle_price = llms_txt.price_markup(bundle) if founding_bundle else BUNDLE_PRICE
    download_intro = f'The current release, notarized by Apple: {f["os"]}, {f["chip"]}, {llms_txt.DISK_FREE}.'
    speed = macos_speed_section(f["os"])
    max_needs = MAX_NEEDS
    if llms_txt.windows():
        max_needs = f'<div class="mac-only">\n{max_needs}</div>\n'
        download_intro = (f'<span class="mac-only">{download_intro}</span> '
                          f'<span class="win-only">{llms_txt.WIN_REQ}, {llms_txt.DISK_FREE}. {llms_txt.WIN_AI}.</span>')
        if speed:
            speed = f'<div class="mac-only">\n{speed}</div>\n'
    import site_score_fixes
    result = {
        SITE / "pricing" / "index.html": page(
            "pricing", "Crisp Video price: AI video upscaler, one-time purchase",
            "Upscale, restore and denoise video offline on Mac and Windows. Crisp Pro is a one-time purchase: no subscription, "
            "30-day refund. Download it free.",
            "Crisp Video: the AI video upscaler you pay for once",
            f"Crisp Video is an AI video upscaler for Mac and Windows. Crisp Pro is a one-time purchase for up to 3 computers, with no "
            f"subscription and a 30-day refund, no reason needed. "
            f"{llms_txt.price_markup(f)} {f['updates'].replace(' included', ' is included').capitalize()}.</p>\n"
            # The bundle offer has a paragraph of its own: a price for three apps must not sit in the sentence that prices Crisp Pro.
            f'  <p class="lede"><a href="{BUNDLE_URL}?src=crisp-pricing" rel="nofollow" data-track="pricing-page-bundle">'
            f'{BUNDLE_LEAD}{bundle_price}{BUNDLE_ACTION}</a>',
            "pricing-page", True,
            "  <h2>What you get free, and what Pro adds</h2>\n" + llms_txt.free_pro_html(f["cap"]) + "\n" + PRICING_FACTS
            + f"  <p>To spend the free {f['cap']} seconds on the part you care about, trim the clip to it, then run Enhance on it or "
              "export with Upscale on export.</p>\n" + pricing_questions(f) + RIVAL_PRICES, show_maker=True,
            inline_style=PRICING_STYLE),
        SITE / "download" / "index.html": page(
            "download", "Download Crisp for Mac and Windows",
            f"Download Crisp Video for Mac and Windows. Free to use: enhanced exports up to {f['cap']} seconds, everything else at full length.",
            "Download Crisp for Mac and Windows",
            f"{download_intro} Free to use: {llms_txt.free_tier(f['cap'], '&ldquo;', '&rdquo;')}; Pro removes the mark and the limit.",
            "download-page", False, speed + max_needs, show_maker=True, inline_style=PURCHASE_STYLE),
        SITE / FACTS_SLUG / "index.html": page(
            FACTS_SLUG, FACTS_TITLE, FACTS_DESC, "Crisp Video facts",
            "Crisp Video is an app for Mac and Windows that restores and upscales video on your own computer. "
            f"You pay once. {llms_txt.price_markup(f)}",
            "facts-page", False, facts_body(f),
            byline_line=('  <div class="updated">By Matthew Kerr, who makes Crisp in Grand Rapids · '
                         f'published {facts_dates()[0]} · last updated {facts_dates()[1]}</div>\n'),
            head_data=facts_head()),
        # THE ADDRESS ON THE FREE MARK (CEO, 2026-11-05): every free video export carries "crispvideo.app" and, under it,
        # "crispvideo.app/w" (crisp scripts/make_watermark.py). This is that door: what Crisp is, and the download tagged
        # src=watermark, so the visits and downloads the mark sends can be counted.
        SITE / "w" / "index.html": page(
            "w", "Made with Crisp: restore and upscale video, offline",
            "You saw “crispvideo.app” on a video. Crisp restores, denoises and upscales video up to 4K on your own Mac or PC, offline. Free to use.",
            "You saw &ldquo;crispvideo.app&rdquo; on a video",
            "That mark is on every free export from Crisp Video. Crisp restores, denoises and upscales old and low-res video up to 4K "
            "on your own Mac or Windows PC, offline: your videos never leave your computer. It is free to use, and Pro removes the mark.",
            "watermark", False),
        # THE ADDRESS ON THE SHARE TAG (CEO, 2026-12-17): the last second of Crisp's "Share before/after" clip says
        # "Restored with Crisp · crispvideo.app/restored" (crisp scripts/make_share_tag.py). This is that door, a page of its own so
        # Plausible counts the visits a shared clip sends apart from direct traffic. Same box as /w (the price and the sale line from
        # the offer master, Download tagged src=restored); noindex like the other doors, so it adds nothing to the sitemap.
        SITE / "restored" / "index.html": page(
            "restored", "Restored with Crisp: restore and upscale old video, offline",
            "You saw a before-and-after made with Crisp. Crisp restores, denoises and upscales old video up to 4K on your own Mac or PC, offline. Free to use.",
            "You saw a video restored with Crisp",
            "The clip wipes from the original footage to the version Crisp restored. Crisp restores, denoises and upscales old and "
            "low-res video up to 4K on your own Mac or Windows PC, offline: your videos never leave your computer. It is free to use, "
            "and Pro removes the mark and the limit.",
            "restored", False,
            "  <h2>Your own before and after</h2>\n"
            "  <p>Open an old home video, a VHS transfer or an early phone clip in Crisp, run Enhance, and use Compare to see the "
            "original and the result side by side before you export. The restore runs on your computer.</p>\n"),
    }
    # The questions' FAQ data is built from the questions the page shows, so the two can never differ.
    import faq_jsonld
    door = SITE / "pricing" / "index.html"
    empty = '<script type="application/ld+json">{"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": []}</script>\n'
    offer_data = llms_txt.offer_schema(llms_txt.facts()) + "\n"
    assert result[door].count(offer_data) == 1, "the offer data on /pricing/ moved"
    result[door], built = faq_jsonld.rebuild(result[door].replace(offer_data, offer_data + empty))
    assert built["action"] == "rebuilt" and len(built["new"]) == 5, built
    door = SITE / FACTS_SLUG / "index.html"
    assert result[door].count(facts_head()) == 1, "the article data on /facts/ moved"
    result[door], built = faq_jsonld.rebuild(result[door].replace(facts_head(), facts_head() + empty))
    assert built["action"] == "rebuilt" and len(built["new"]) == 4, built
    if not (founding_bundle or llms_txt.change_live(f)):
        result = {p: offer.render_html(s, sale_clock.now()) for p, s in result.items()}
    return {p: sitewide_chrome.language_row(p, sitewide_chrome.max_offer(site_score_fixes.finish(p, s))) for p, s in result.items()}


def windows_line(src: str, *, gpu_note: bool = True) -> str:
    """The Windows download line: one definition, llms_txt.windows_line (the in-article boxes use it too)."""
    return llms_txt.windows_line(src, gpu_note=gpu_note)


#: the home page's Windows line sits between these markers, under the hero's Mac button; this file writes it and --check reads it
WIN_HOME = re.compile(r"<!-- windows-download:begin -->.*?<!-- windows-download:end -->", re.S)


#: the Windows hero button (before the Mac button), written the same way
WIN_HERO = re.compile(r"<!-- windows-hero:begin -->.*?<!-- windows-hero:end -->", re.S)
# the "Get Crisp" step further down offered only the Mac download, so a PC visitor who scrolled, or a PC buyer sent there
# from the thank-you page, found no installer (Windows buy-path audit, 2026-11-08)
WIN_STEP = re.compile(r"<!-- windows-step:begin -->.*?<!-- windows-step:end -->", re.S)
FREE_DOWNLOADS = re.compile(r"(?m)^( *)<!-- free-downloads:begin -->.*?^\1<!-- free-downloads:end -->", re.S)
HOME_TIER_LISTS = {"Free": "free-list", "Pro adds": "pro-list"}
# Not "and no time limit": enhanced videos stop at 15 seconds on Free (CEO order 2026-12-18 removed that phrase everywhere).
HOME_FREE_LEDE = "Free forever on your computer: edit, preview and export, offline on Mac and Windows, with no account."
RESTORED_FREE_LEDE = "The whole app on Mac and Windows, offline, with no account."


def home_bundle_sale(source: str) -> str:
    pattern = rf'(<a href="{re.escape(BUNDLE_URL)}\?src=crisp-home"[^>]*>).*?(?=</a>)'
    source, count = re.subn(pattern, lambda m: m[1] + BUNDLE_LEAD + BUNDLE_PRICE + BUNDLE_ACTION, source)
    assert count == 1, f"index.html: expected one bundle price, found {count}"
    return source


def home_price_change(source: str, f: dict) -> str:
    import offer
    if llms_txt.founding_live(f):
        return source
    from faq_jsonld import rebuild

    # Refresh only the three hand-placed price lines and the FAQ that mirrors one.
    price = llms_txt.money(f["price"])
    regular = llms_txt.PRICE_ONCE.format(price=price)
    copy = llms_txt.price_copy(f)
    for start in ('<p class="lede-price">', '<summary>What does it cost?</summary>'):
        pattern = (r'(' + re.escape(start) + r'[^\n]*?<span data-launch-price[^>]*? data-full-price=")'
                   r'[^"]+(">)[^<]+(</span>)')
        source = re.sub(pattern, lambda m: m[1] + regular + m[2] + copy + m[3], source, count=1)
    note = llms_txt.change_note(f)
    if f.get("change"):
        source = re.sub(r'<p class="price-change" data-crisp-offer-line[^>]*>[^<]*</p>', '', source)
    pattern = (r'(<(?:h2|div) class="name">Crisp Pro</(?:h2|div)><div class="price grad-price">'
               r'<span data-launch-price data-full-price=")[^"]+(">)[^<]+(</span> <small>once</small></div>\n)'
               r'(?: *<p class="price-change">[^<]*</p>\n)?')
    change = f'        <p class="price-change">{note}</p>\n' if note else ""
    source = re.sub(pattern, lambda m: m[1] + price + m[2] + price + m[3] + change, source, count=1)
    if f.get("change"):
        formatted = re.compile(r'(<span data-launch-price data-price-format="(?:with-next|comparison)" data-full-price=")'
                               r'[^"]+(">)[^<]+(</span>)')
        source = formatted.sub(lambda m: m[1] + regular + m[2] + regular + m[3], source)
    if not note and not f.get("change"):
        source = re.sub(r'(<div class="price grad-price">[^\n]+?</small></div>)(?:<p [^>]*data-crisp-offer-line[^>]*>[^<]*</p>)?',
                        lambda m: m[1] + offer.paragraph(sale_clock.now(), cls="price-change"), source, count=1)
        source = offer.render_html(source, sale_clock.now())
    return rebuild(source)[0]


#: The home page's own style and script: a new address whenever the file changes, so nobody meets the new page in old styles.
HOME_FILE = re.compile(r'((?:href|src)="/)(home/home\.(?:css|js))(?:\?v=[0-9a-f]+)?(?=")')


def home(s: str) -> str:
    import offer
    restored = RESTORED_FREE_LEDE in s
    # The two Windows buttons outside the marked blocks are typed, so a Windows release left them on the old installer (2026-12-25).
    s = llms_txt.current_windows(s)
    for rx, name in ((WIN_HOME, "windows-download"), (WIN_HERO, "windows-hero"), (WIN_STEP, "windows-step")):
        assert rx.search(s), f"index.html: the {name} markers are gone"
    src = "home-pricing-free"
    windows_url = llms_txt.dl_win_url(f"{src}-windows")
    if not windows_url:
        raise SystemExit("landing_pages: the home Free card needs a valid updater-windows.json")
    downloads = (
        '<!-- free-downloads:begin -->\n'
        '<div class="tier-dl">\n'
        f'<a class="btn btn-ghost" data-track="pricing-free" href="{llms_txt.dl_url(src)}" rel="nofollow">Download free for Mac</a>\n'
        f'<a class="btn btn-ghost" data-track="pricing-free-windows" href="{windows_url}" rel="nofollow">Download free for Windows</a>\n'
        '</div>\n'
        '<!-- free-downloads:end -->'
    )
    s, count = FREE_DOWNLOADS.subn(lambda m: indent(downloads, m[1]), s)
    if count != 1:
        raise SystemExit(f"index.html: expected one marked free-downloads block, found {count}")
    f = llms_txt.facts()
    cap = f["cap"]
    if not llms_txt.founding_live(bundle_facts()):
        s = home_bundle_sale(s)
    s = home_price_change(s, f)
    s = llms_txt.home_offer_schema(s, f)
    for title, items in llms_txt.free_pro_lists(cap):
        name = HOME_TIER_LISTS[title]
        if name == "free-list":
            items = (RESTORED_FREE_LEDE if restored else HOME_FREE_LEDE, *items[1:])
        pattern = rf"^( *)<!-- {name}:begin -->\n.*?^\1<!-- {name}:end -->"
        block = f"<!-- {name}:begin -->\n{llms_txt.free_pro_items_html(items)}\n<!-- {name}:end -->"
        s, count = re.subn(pattern, lambda m: indent(block, m[1]), s, flags=re.M | re.S)
        assert count == 1, f"index.html: expected one marked {name} block, found {count}"
    s = WIN_HOME.sub(lambda _m: "<!-- windows-download:begin -->" + windows_line("home-hero", gpu_note=restored) + "<!-- windows-download:end -->", s, count=1)
    s = WIN_HERO.sub(lambda _m: "<!-- windows-hero:begin -->" + llms_txt.windows_hero_button("home-hero-win", "Download free for Windows") + "<!-- windows-hero:end -->", s, count=1)
    s = WIN_STEP.sub(lambda _m: "<!-- windows-step:begin -->" + windows_line("home-download-section", gpu_note=restored) + "<!-- windows-step:end -->", s, count=1)
    import picture_address
    s = HOME_FILE.sub(lambda m: m[1] + picture_address.address(m[2]), s)
    import site_score_fixes
    s = s if llms_txt.founding_live(f) or llms_txt.change_live(f) else offer.render_html(s, sale_clock.now())
    return site_score_fixes.finish(SITE / "index.html", s)


def page404(s: str) -> str:
    b = box("404", False)
    if "data-landing-box" in s:
        return BOX.sub(lambda _m: b, s, count=1)
    a = '<a class="btn" href="/">Back to Crisp</a>'
    assert s.count(a) == 1, "404.html: the Back to Crisp button moved"
    return s.replace(a, b + '<p><a class="btn btn-ghost" href="/">Back to Crisp</a></p>')


def selftest() -> int:
    """Render in memory with site-side fixture facts; never read the app checkout or write a page."""
    import json
    import subprocess
    from unittest.mock import Mock, patch
    import new_pages
    import shipped_comments

    assert BUYER_PLATFORM_HEAD in (SITE / "index.html").read_text(), "keep buyer platform detection the same as the home page"
    engine = Mock()
    engine.read_text.return_value = (f'PRICE_USD = {new_pages.PRICE_USD}\n'
                                   f'FOUNDING_OFF_USD = Decimal("{new_pages.PRICE_USD - Decimal("9.99")}")\n'
                                   f'LAUNCH_ENDS = "{BUNDLE_FOUNDING_ENDS}"\n'
                                   f'FREE_EXPORT_CAP_SECONDS = {new_pages.FREE_EXPORT_CAP_SECONDS}\n')
    with patch.object(llms_txt, "ENGINE", engine):
        f = llms_txt.facts()
        assert llms_txt.windows(), "selftest needs the repo's published Windows manifest"
        rendered = pages()
        for slug, src in (("download", "download-page"), ("pricing", "pricing-page"), ("w", "watermark"), ("restored", "restored")):
            s = rendered[SITE / slug / "index.html"]
            platform_head = BUYER_PLATFORM_HEAD if src in BUYER_BOX_SOURCES else WINDOWS_HEAD
            assert s.index(platform_head) < s.index('<link rel="stylesheet"')
            assert f'<link rel="canonical" href="{llms_txt.BASE}/{slug}/">' in s
            actions = re.search(r'<p class="pbox-actions">(.*?)</p>', s).group(1)
            assert actions.startswith('<a class="btn win-btn"')
            assert f'data-track="{src}-windows"' in actions
            assert f'href="{llms_txt.dl_win_url(src + "-windows")}"' in actions
            assert f'href="{llms_txt.dl_url(src)}"' in actions
            assert 'data-crisp-checkout' in actions
            fine = re.search(r'<p class="pbox-fine fine-win">(.*?)</p>', s).group(1)
            assert llms_txt.WIN_REQ in fine and llms_txt.WIN_GPU in fine
            assert f'{f["refund_days"]}-day refund' in fine and llms_txt.MS_STORE in fine
            assert 'macOS' not in fine and 'Apple' not in fine
            assert '<p class="pbox-fine mac-only">' in s
            title = re.search(r'<title>(.*?)</title>', s).group(1)
            assert len(title) <= 60
            assert f'<meta property="og:title" content="{title}">' in s
            assert f'<meta name="twitter:title" content="{title}">' in s
            assert not shipped_comments.clean(s, "html")[1]
        download = rendered[SITE / "download" / "index.html"]
        title = "Download Crisp for Mac and Windows"
        assert f'<title>{title}</title>' in download and f'<h1>{title}</h1>' in download
        assert '<span class="mac-only">The current release, notarized by Apple:' in download
        assert f'<span class="win-only">{llms_txt.WIN_REQ}' in download
        assert 'win-btn' not in box("404", False)
        with patch.object(llms_txt, "windows", return_value=None):
            for s in pages().values():
                assert WINDOWS_HEAD not in s and BUYER_PLATFORM_HEAD not in s
                assert 'win-btn' not in s and 'fine-win' not in s and 'mac-only' not in s
                assert 'Download free for Mac' in s and 'macOS' in s
        for src, buy_first in (("download-page", False), ("pricing-page", True)):
            actions = re.search(r'<p class="pbox-actions">(.*?)</p>', box(src, buy_first, True)).group(1)
            mac = re.search(r'<a class="([^"]+)"[^>]*>Download free for Mac</a>', actions).group(1)
            assert ("btn-ghost" in mac) == buy_first

    scripts = [head.removeprefix("<script>").removesuffix("</script>") for head in (WINDOWS_HEAD, BUYER_PLATFORM_HEAD)]
    cases = {"Windows NT 10.0; Win64; x64": True, "Windows NT 10.0; Mobi": False, "Macintosh; Intel Mac OS X": False,
             "Linux x86_64": False, "iPhone": False, "Android": False, "": False}
    probe = """const vm = require('node:vm');
const {scripts, cases} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
for (const script of scripts) for (const [userAgent, expected] of Object.entries(cases)) {
  const classes = new Set();
  vm.runInNewContext(script, {navigator: {userAgent}, document: {documentElement: {classList: {add: c => classes.add(c)}}}});
  if (classes.has('win') !== expected) throw new Error(userAgent);
}
"""
    subprocess.run(["node", "-e", probe], input=json.dumps({"scripts": scripts, "cases": cases}),
                   text=True, check=True, timeout=10)
    print("OK: three landing templates, platform links and requirements, titles, Mac fallback and seven user agents; no pages written")
    return 0


def main(argv: list[str]) -> int:
    return _run(_parse_args(argv))


def _run(args) -> int:
    import offer
    if args.selftest:
        return selftest()
    import de_pages

    prepare_facts()
    check = args.check
    want = pages()
    p404 = SITE / "404.html"
    want[p404] = sitewide_chrome.max_offer(page404(p404.read_text()))
    if not llms_txt.founding_live(llms_txt.facts()):
        want[p404] = offer.render_html(want[p404], sale_clock.now())
    ph = SITE / "index.html"
    want[ph] = home(ph.read_text())
    import site_score_fixes
    want = {p: site_score_fixes.finish(p, s) for p, s in want.items()}
    stale = [str(p.relative_to(SITE)) for p, s in want.items() if not p.is_file() or p.read_text() != s]
    if check:
        print(f"landing pages: {'stale ' + ', '.join(stale) if stale else 'current'}")
        de_result = de_pages.write(check=True)
        return 1 if stale or de_result else 0
    for p, s in want.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(s)
    for p in want:                 # the chrome is in the template already, so this changes nothing — and
        sitewide_chrome.apply(p)   # if sitewide_chrome ever grows a new piece, --check then reports stale
    print(f"wrote {', '.join(str(p.relative_to(SITE)) for p in want)}")
    return de_pages.write()


if __name__ == "__main__":
    raise SystemExit(_run(_args))
