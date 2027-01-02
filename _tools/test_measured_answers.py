#!/usr/bin/env python3
"""Offline checks for the C2, C5 and C9 answers.

Published source copy is checked against the job's base commit too, so adding a
number to an answer cannot make that number its own evidence.
"""
from datetime import date, datetime
from difflib import SequenceMatcher
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import unittest
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import content_hash
from end_sale import Rewrite, Sale
import landing_pages
import llms_txt
import offer
import picture_address
import product_box
import sale_clock
import site_score_fixes
import sitewide_chrome
from sale_test_facts import sale_engine
import schema_matches_page as schema
from test_first_party_links_1207 import BUY, DOWNLOAD, HUB, ORIGIN
from utc_date import utc_today

# 20 Nov 2026 (Article Studio): find the reviewed compared-pages commit by its subject, not its hash, so a rebase keeps
# this test working. Falls back to the original hash if the subject is not in this history.
def _compared_commit():
    import subprocess as _sp
    out = _sp.run(["git", "log", "--format=%H", "-n", "1", "--fixed-strings",
                   "--grep=codex: cx-20261120-1400-crispsite-best-compared Reworked seven pages"],
                  cwd=str(Path(__file__).resolve().parent.parent), capture_output=True, text=True).stdout.strip()
    return out or "90ae8a080e8832b077312d84fb06496a25674d77"


COMPARED = _compared_commit()



ROOT = Path(__file__).resolve().parent.parent
BASE = "a034b2e911134e179e0a56912ec503c3a6b8d3d3"
# Reviewed pages through the 15c8ef19 analytics update. The snapshots also
# include the releases, the 4K copy edits and the new Windows requirements.
REVIEWED = "15c8ef19"
# Rival re-read of 1 December 2026: Blackmagic's page shows DaVinci Resolve Studio at $295 with no sale, so the
# $236 sale the reviewed page named has ended. Each edit must land exactly once on the reviewed page.
REREAD_20261201 = {
    'best/free-video-upscaler-mac/index.html': (
        ('<td>Sale $236.00 one-time, regular $295</td>', '<td>$295 one-time</td>'),
        (': Sale $236.00 one-time, regular $295; ', ': $295 one-time; '),
    ),
}
# CEO, 23 December 2026: what Crisp does free at any length comes first, then the 15-second limit in one plain line (was limits first, 18 December).
FREE_LINE_20261223 = {
    'best/free-video-upscaler-mac/index.html': (
        ("Crisp's free version works offline, with no account or time limit, and includes the full editor and preview. "
         "AI exports for upscale, restore and colour stop at 15 seconds per export. Free video and GIF exports carry a small \"crispvideo.app\" mark. "
         "All other exports run at full length. ",
         'Crisp\'s free version works offline, with no account, and includes the full editor and preview. Trimming, compressing and converting have no time limit: those exports run at full length. AI exports for upscale, restore and color stop at 15 seconds per export. Free video and GIF exports carry a small "crispvideo.app" mark. Pro, paid once, removes both. No upload, no subscription. '),
    ),
}
# CEO, 30 December 2026: assistants answer this question with FrameScale AI, so the page says what it states and what Crisp does differently.
FRAMESCALE_20261230 = {
    'best/free-video-upscaler-mac/index.html': (
        ('<h2>HandBrake:',
         '<h2>FrameScale AI: free, with no length limit</h2>\n<p>FrameScale AI is a free, open-source app for Mac, Windows and Linux. Its site states no watermark, no account and no limit on resolution or length. If you need a long video upscaled with AI and want to pay nothing, try it first. We have not run it, so we make no claim about its speed or picture quality.</p>\n<p><strong>What it offers that Crisp\'s free version does not:</strong> full-length AI exports with no mark. It also runs on macOS 12 and on Intel Macs; Crisp needs macOS 14 and Apple silicon. Its source code is public; Crisp\'s is not.</p>\n<p><strong>What Crisp does differently:</strong> Crisp\'s Mac release is notarized by Apple and its Windows installer is signed. FrameScale\'s own pages say its builds are not, and show how to get past the warnings. Crisp also enlarges photos on a Mac, which FrameScale\'s pages do not list. We publish a Mac timing: on an M1 Ultra busy with other work, Crisp 1.0.2687 took 1 minute 20 seconds to take ten seconds of 1080p video to 4K, measured on 29 December 2026.</p>\n<p>FrameScale facts from framescale.org and its README, read 30 December 2026. More in <a href="/vs/framescale-alternative/">Crisp and FrameScale side by side</a>.</p>\n<h2>HandBrake:'),
        ('"text":"Yes, of two kinds. Real-ESRGAN is free and open source; it works on still frames',
         '"text":"Yes, of two kinds. FrameScale AI is a free, open-source app whose site states no watermark and no length limit. Real-ESRGAN is also free and open source; it works on still frames'),
        ('<p>Yes, of two kinds. Real-ESRGAN is free and open source; it works on still frames',
         '<p>Yes, of two kinds. FrameScale AI is a free, open-source app whose site states no watermark and no length limit. Real-ESRGAN is also free and open source; it works on still frames'),
    ),
}
# Order 2 (CEO, 19 December 2026): a quotable four-step answer and the blurry-video heading under the Quick answer, and the
# 1080p ratio from 640 by 480 corrected to about 7 (6.75) on 16 December (413c78cf).
ANSWER_STEPS_20261219 = {
    "how-to/upscale-video-on-mac/index.html": (
        ("1920 by 1080 about 5 (the sweet spot)", "1920 by 1080 about 7 (the sweet spot)"),
        ('<p class="lede">Drop the clip into Crisp and press <strong>Run</strong> in',
         '<h2 id="upscale-in-four-steps">Upscale a video on a Mac in four steps</h2>\n  <ol>\n    <li><strong>Crisp (free, offline).</strong> Download it, open it and drop your video in. Crisp does the work on your own Mac.</li>\n    <li><strong>Choose the size.</strong> Pick Auto, or set Scale to 2× on 1080p footage for 4K (3840 by 2160); from a 480p source, aim for 1080p.</li>\n    <li><strong>Try 15 seconds first.</strong> Free enhanced exports stop at 15 seconds and carry a small crispvideo.app mark.</li>\n    <li><strong>Export.</strong> Crisp saves a new file beside your original; Pro, paid once, removes the mark and the limit.</li>\n  </ol>\n  <h2 id="blurry-video-clearer">Make a blurry video clearer</h2>\n  <p>To make a blurry video clearer on a Mac, open it in Crisp, let Auto sharpen, denoise and upscale it on your computer, and export a short piece first, because how much detail comes back depends on how soft the original is.</p>' + "\n  " + '<p class="lede">Drop the clip into Crisp and press <strong>Run</strong> in'),
    ),
}
# Order 2 C2 (19 December 2026): the title and heading take the question's own words, "AI" included.
RETITLED_20261219 = {
    "best/free-video-upscaler-mac/index.html": ("Free video upscalers for Mac compared", "Free AI video upscalers for Mac compared"),
}
# CEO, 22 December 2026: the description says what Crisp is and names it, for people who ask a chatbot. 23 December: free at any length first, then the limit.
REDESCRIBED_20261222 = {
    "best/free-video-upscaler-mac/index.html": (
        "Free video enlargement routes for Mac, their limits, local and web processing, and paid alternatives. "
        "Vendor facts checked 20 November 2026.",
        'Crisp is a free video app for Mac, offline with no account: trim, compress and convert at any length. Free AI upscales run up to 15 seconds. See the others too.'),
}
# Reviewed first paragraphs from 8 December 2026.
CRISP_CASE_20261208 = {
    "best/ai-video-enhancer-mac/index.html": (
        '<p data-crisp-case>Crisp runs offline on your own Mac or Windows computer, sharpens video and '
        'uses AI to upscale it on supported hardware, and offers a free version or Pro for $29.99 once.</p>'
    ),
    "best/free-video-upscaler-mac/index.html": (
        '<p data-crisp-case>Crisp upscales video offline on your own Mac or Windows computer and has a '
        'free version with Pro available for $29.99 once.</p>'
    ),
    "best/image-upscaler-mac/index.html": (
        '<p data-crisp-case>Crisp works offline to enlarge photos and upscale video on Mac, and to '
        'upscale video, not photos, on Windows, with a free version and Pro for $29.99 once.</p>'
    ),
    "best/index.html": (
        '<p data-crisp-case>Crisp restores, denoises and upscales video up to 4K offline on your own '
        'Mac or Windows computer, and it has a free version with Pro available for $29.99 once.</p>'
    ),
    "best/photo-enhancer-mac/index.html": (
        '<p data-crisp-case>Crisp works offline to sharpen photos, reduce their grain and upscale '
        'video on Mac, and to upscale video, not photos, on Windows, with a free version and Pro for $29.99 once.</p>'
    ),
    "best/video-compressor-for-mac/index.html": (
        '<p data-crisp-case>Crisp compresses videos offline on your own Mac or Windows computer and has '
        'a free version with Pro available for $29.99 once.</p>'
    ),
    "best/video-converter-for-mac/index.html": (
        '<p data-crisp-case>Crisp converts videos offline on your own Mac or Windows computer and has '
        'a free version with Pro available for $29.99 once.</p>'
    ),
}
CASE = re.compile(r'<p data-crisp-case>.*?</p>', re.S)


def live_price():
    """Crisp's price at the test clock, from the one master (offer.py)."""
    return offer.money(offer.amount(sale_clock.now()))


def reviewed_case(html):
    """Take the reviewed first paragraph out of html: (html without it, the paragraph as reviewed or None).

    Its Crisp price is a marked, live-rendered element, so the paragraph is matched in its list-price form (the
    reviewed text, via offer.mask). Its price must be a marked price that lists the list price and shows what the
    master gives at the test clock, so a hand-written or stale price in it fails here."""
    for found in CASE.finditer(html):
        reviewed = offer.mask(found[0])
        if reviewed not in CRISP_CASE_20261208.values():
            continue
        prices = [(offer.attr(m[2], 'full-price'), m[4]) for m in offer.MARK.finditer(found[0])
                  if m[3] == 'launch-price']
        assert len(prices) == 1, 'the reviewed paragraph needs one marked Crisp price: ' + found[0]
        listed, shown = prices[0]
        assert listed == offer.money(offer.amount(offer.TIMES[0])), 'marked price must list the list price: ' + listed
        assert shown == live_price(), f'marked price shows {shown}, the master gives {live_price()}'
        return html[:found.start()] + html[found.end():], reviewed
    return html, None


PAGES = {
    "how-to/restore-old-film-footage-mac/index.html": (
        "/vs/video2x-alternative-mac/", "newsreel test",
        ("6-second", "4×", "17.5 seconds", "M1 Ultra"),
    ),
    "how-to/upscale-video-on-mac/index.html": (
        "/learn/why-4k-exports-take-so-long/", "4K timing test",
        ("40-second", "1080p", "4K", "3 min 26 s", "M1 Ultra"),
    ),
    "best/free-video-upscaler-mac/index.html": (
        "/how-to/upscale-video-on-mac/", "demo clip test",
        ("29 seconds", "132 frames", "M1 Ultra"),
    ),
}
QUICK = re.compile(r'<div class="quick"><strong>Quick answer</strong>.*?</div>', re.S)
ANSWER = re.compile(r'<p class="lede" id="measured-answer">(.*?)</p>', re.S)
NUMBER = re.compile(r"(?<![\d.])\d+(?:[,.]\d+)*(?![\d.])")
DATE_TEXT = r"(?:\d{4}-\d{2}-\d{2}|\d{1,2} [A-Za-z]+ \d{4})"
DATE_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class Visible(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.links = []
        self.skip = []
        self.link = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in {"head", "script", "style", "template", "noscript"}:
            self.skip.append(tag)
        if self.skip:
            return
        if tag in {"p", "td", "th", "li", "br", "div", "figcaption"}:
            self.parts.append(" ")
        if tag == "a":
            self.link = [attrs.get("href", ""), []]
            self.links.append(self.link)

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag == "a":
            self.link = None
        if tag in {"p", "td", "th", "li", "div", "figcaption"}:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)
            if self.link is not None:
                self.link[1].append(data)

    @property
    def text(self):
        return " ".join("".join(self.parts).split())


def visible(raw):
    page = Visible()
    page.feed(raw)
    page.close()
    return page


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True,
                          capture_output=True).stdout.decode("utf-8")


def date_value(text):
    return (datetime.strptime(text, "%d %B %Y").date() if " " in text
            else date.fromisoformat(text))


def lastmod_problem(entry, modified, minimum):
    try:
        day = date.fromisoformat(modified)
    except (TypeError, ValueError):
        return "missing or invalid JSON-LD dateModified"
    if day.isoformat() != modified or not date.fromisoformat(minimum) <= day <= utc_today():
        return f"dateModified {modified} is outside the allowed range starting {minimum}"
    if [node.text for node in entry.findall(DATE_NS + "lastmod")] != [modified]:
        return "sitemap lastmod disagrees with dateModified"
    return None


def check_page_dates(test, root, name, source, minimum):
    bylines = schema.BYLINE.findall(source)
    test.assertEqual(len(bylines), 1, f"{name}: expected one byline")
    dates = re.findall(r"last updated (" + DATE_TEXT + r")\b", schema.text_of(bylines[0]))
    test.assertEqual(len(dates), 1, f"{name}: expected one visible update date")
    shown = date_value(dates[0]).isoformat()
    blocks = [block for block in schema.blocks(source)
              if block.get("@type") in ("Article", "HowTo", "CollectionPage")]
    test.assertTrue(blocks, f"{name}: missing dated JSON-LD")
    url = "https://crispvideo.app/" + name.removesuffix("index.html")
    entries = [entry for entry in ET.parse(root / "sitemap.xml").getroot().findall(DATE_NS + "url")
               if entry.findtext(DATE_NS + "loc") == url]
    test.assertEqual(len(entries), 1, f"{name}: expected one sitemap entry")
    for block in blocks:
        modified = block.get("dateModified")
        problem = lastmod_problem(entries[0], modified, minimum)
        test.assertIsNone(problem, f"{name}: {problem}")
        test.assertEqual(shown, modified, f"{name}: visible update date disagrees with dateModified")


def without_update_dates(source):
    # The first-screen strip (product_box.strip) is generated chrome with its own test, like the boxes and the sale bar hash.
    source = product_box.STRIP.sub("", source)
    source = re.sub(r'("dateModified":\s*")\d{4}-\d{2}-\d{2}(?=")', r"\1DATE", source)
    source = re.sub(r"(sale-bar\.js\?v=)[0-9a-f]{8}", r"\1HASH", source)
    return schema.BYLINE.sub(
        lambda m: re.sub(r"(last updated )" + DATE_TEXT, r"\1DATE", m[0]), source)


PHOTO_MAX_OLD = "Max is paused while we add its AI label."
PHOTO_MAX_NEW = "On Mac, Pro includes Photo Max and Video Max."


def reviewed_december_edits(test, name, approved, source=None, reprice=lambda text: text):
    # Only the changed lines of the four merged Max hold edits (635f493d,
    # e8e111f9, 8562cb34, b79c7089). Keep all other bytes from the old review.
    before = "c4d40ff358baee94ec3e1d5e6befee6f1bf0001c"
    after = "b79c7089b88f4541b1f1e6cead277a0169d3506e"
    old, new = ([reprice(line) for line in without_update_dates(git("show", f"{rev}:{name}")).splitlines(keepends=True)]
                for rev in (before, after))
    for kind, i, j, k, end in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if kind == "equal":
            continue
        original = "".join(old[i:j])
        test.assertEqual(approved.count(original), 1, f"{name}: expected one Max edit at line {i + 1}")
        approved = approved.replace(original, "".join(new[k:end]), 1)

    # f838c652 and bdf5b56c:backend/crisp_engine/paths.py (20 Dec):
    # both Max modes offered on Mac. Apply the exact new wording only to
    # current pages. Keep the historical sale-end replay byte comparison.
    approved = approved.replace(PHOTO_MAX_OLD, PHOTO_MAX_NEW)

    # Every Windows release rewrites the installer link and the visible version in each box. The reviewed page holds 1.0.2193;
    # the current version is read from the Windows manifest, the way the generators read it. (Typed per release it went stale
    # at 1.0.2332 and this test failed on every Windows release after it, 2026-12-17.)
    version = llms_txt.windows()["version"]
    for original, replacement in (
        ("Crisp-1.0.2193-x64-setup.exe", f"Crisp-{version}-x64-setup.exe"),
        ("Download Crisp 1.0.2193 for Windows", f"Download Crisp {version} for Windows"),
    ):
        test.assertEqual(approved.count(original), 2, f"{name}: expected two copies of {original}")
        approved = approved.replace(original, replacement)
    return approved


#: Edits to words that the December replay rewrites itself, so they can only be pinned after it: page -> [(old, new)].
OLD_FILM_WARNING = "Leave it off for shots with fast movement: there it can leave a faint double edge."
LATER_EDITS = {
    # 1 January 2027: The dust warning follows the checkbox in the visible step and its HowTo data.
    "how-to/restore-old-film-footage-mac/index.html": (
        ("Under Old film there are two tick boxes: Remove dust & blotches and Steady the brightness. "
         "Use either alone or both together, they're independent.",
         "Under Old film you can use either tick box on its own or both together. "
         "The boxes are Steady the brightness and Remove dust & blotches. " + OLD_FILM_WARNING),
        ('Under <strong>Old film</strong> there are two tick boxes: <strong>Remove dust &amp; blotches</strong> '
         "and <strong>Steady the brightness</strong>. Use either alone or both together, they're independent.",
         'Under <strong>Old film</strong> you can use either tick box on its own or both together. '
         'The boxes are <strong>Steady the brightness</strong> and <strong>Remove dust &amp; blotches</strong>. '
         + OLD_FILM_WARNING),
    ),
}


def windows_end_edits(slug):
    """What a hand-written end section gained for Windows visitors on 22 December 2026 (CEO): their installer first, their own needs."""
    mac = f'<a class="btn" data-track="cta" href="{llms_txt.dl_url(slug + "-cta")}"'
    return [
        (mac, f'<a class="btn win-btn" data-track="cta-windows" href="{llms_txt.dl_win_url(slug + "-cta-windows")}" rel="nofollow">'
              'Download Crisp for Windows</a> ' + mac),
        ('margin-bottom:0">Apple Silicon · macOS 14+ · Notarized ·',
         'margin-bottom:0"><span class="mac-only">Apple Silicon · macOS 14+ · Notarized</span>'
         '<span class="win-only">Windows 10 or 11, 64-bit</span> ·'),
    ]


#: Those end sections, checked against the page as it stands, so they go in after every other edit.
WINDOWS_ENDS = {
    'how-to/upscale-video-on-mac/index.html': lambda: windows_end_edits('how-to-upscale-video-on-mac') + [
        ('<p>Free to use on your Mac. Own it once,',
         '<p>Free to use on your <span class="mac-only">Mac</span><span class="win-only">PC</span>. Own it once,')],
    'vs/topaz-alternative-mac/index.html': lambda: windows_end_edits('vs-topaz-alternative-mac') + [
        # two links on this page carry the same words, so the button says where it is
        ('rel="nofollow">Download Crisp for Windows</a>', 'rel="nofollow" aria-label="Download Crisp for Windows, end of the page">Download Crisp for Windows</a>'),
        ('on an Apple Silicon Mac.\n', 'on an Apple Silicon Mac, or Windows 10 or 11, 64-bit.\n'),
        ('Download it free for Mac</a>.\n', 'Download it free for Mac</a> or <a href="'
         + llms_txt.dl_win_url('vs-topaz-alternative-mac-windows') + '" rel="nofollow">download Crisp for Windows</a>.\n')],
}
# Example pictures changed on 22 December 2026 (owner: every example must show a plain difference on a phone), written out
# in full in their own file. Each old text must be on the reviewed page exactly once; everything else still has to match.
EXAMPLE_EDITS = json.loads((Path(__file__).with_name('example_edits_20261222.json')).read_text(encoding='utf-8'))


def check_reviewed_copy(test, name, source, edits=(), *, sale=None, current_urls=False):
    approved = git("show", f"{REVIEWED}:{name}")
    # e526eab0 (SEO-CHANGES.tsv, 19 Dec) applies to current pages. The
    # 97340d61 sale replay must retain its November title on both sides.
    if current_urls and name in RETITLED_20261219:
        approved = approved.replace(*RETITLED_20261219[name])
    if current_urls and name in REDESCRIBED_20261222:
        approved = approved.replace(*REDESCRIBED_20261222[name])
    # Later reviewed edits, applied to the reviewed page: each must land exactly once.
    for old, new in edits:
        test.assertEqual(approved.count(old), 1, f"{name}: re-pinned edit does not land once: {old[:60]!r}")
        approved = approved.replace(old, new)
    with sale_engine():
        reviewed_sale = Sale(ROOT)
    sale = sale if sale is not None else Sale(ROOT)
    reviewed_price = llms_txt.money(reviewed_sale.products["crisp"]["price"])
    current_price = llms_txt.money(sale.products["crisp"]["price"])
    path = Path(name)
    # If any sale edits remain, the whole page must still match the original review.
    with sale_clock.at(sale.end):
        if Rewrite(sale, path, source).run() == Rewrite(reviewed_sale, path, source).run() == source:
            approved = Rewrite(reviewed_sale, path, approved).run()
            old = llms_txt.money(reviewed_sale.products["crisp"]["price"])
            new = llms_txt.money(sale.products["crisp"]["price"])
            # These forms belong to Crisp in the reviewed English pages.
            approved = approved.replace(f'data-full-price="{old}"', f'data-full-price="{new}"')
            approved = approved.replace(f'data-full-price="{old} once."', f'data-full-price="{new} once."')
            approved = approved.replace(f'>{old}</span> once', f'>{new}</span> once')
            approved = approved.replace(f'{old} once.', f'{new} once.')
            approved = approved.replace(f'one-time purchase for Mac at {old}.', f'one-time purchase for Mac at {new}.')
    if current_urls:
        def reprice(text):
            # Those two commits quote the price the reviewed pages held; the page under test quotes today's.
            for form in ('{} once.', 'one-time purchase for Mac at {}.'):
                text = text.replace(form.format(reviewed_price), form.format(current_price))
            return text
        approved = reviewed_december_edits(test, name, approved, source, reprice)
        for route in (BUY, DOWNLOAD):
            approved = approved.replace(f'href="{HUB}{route}?', f'href="{ORIGIN}{route}?')
    if current_urls:
        for old, new in LATER_EDITS.get(name, ()):
            test.assertEqual(approved.count(old), 1, f"{name}: later edit does not land once: {old[:60]!r}")
            approved = approved.replace(old, new)
    # The nav Download link goes to the clean download door (2026-12-21); the reviewed copy takes that one change, nothing else.
    # The page under test may be an older one (test_reviewed_pages_survive_sale_end): it keeps the link it was reviewed with.
    if not sitewide_chrome.NAV_QUERY.search(source):
        approved = sitewide_chrome.NAV_QUERY.sub(r"\1\2", approved)
    # The shared company block gained the links to /support/ (2026-12-21), /pricing/ and /download/ (2026-12-22). Only that exact block is exchanged, and
    # only when the page under test carries it (the sale-end replay builds its source from the reviewed copy, without it).
    if sitewide_chrome.KCO in source:
        before = sitewide_chrome.KCO.replace(sitewide_chrome.OWN_LINKS, "")
        approved = approved.replace(before, sitewide_chrome.KCO)
    # The row of translated home pages under the company block (Search desk, 2026-12-22): that exact row, in that one place.
    row = "\n  " + sitewide_chrome.LANG_ROW
    if sitewide_chrome.KCO + row in source:
        approved = approved.replace(sitewide_chrome.KCO, sitewide_chrome.KCO + row)
    # The strip pages carry the shared platform switch (2026-12-22, product_box.place_switch), so a Windows visitor sees the
    # Windows download first. The reviewed copy takes exactly what the generator writes, and only when the page under test has it.
    if landing_pages.WINDOWS_HEAD in source:
        approved = product_box.place_switch(approved, "/" + name.removesuffix("index.html"))
    # Allow the shared sale bar only in the exact form the generator writes.
    if "sale-bar.js" in source:
        approved = sitewide_chrome.add_sale_bar(approved)
    # The shared track.js tag carries a content stamp (73dda044, 2026-12-16) that moves whenever track.js does; the reviewed
    # copy holds the unstamped tag, so it takes the stamp the generators write now (only when the page under test carries it:
    # test_reviewed_pages_survive_sale_end builds its source from the reviewed copy, unstamped).
    if sitewide_chrome.TRACK and sitewide_chrome.TRACK in source:
        approved = sitewide_chrome.TRACK_RE.sub(lambda m: sitewide_chrome.TRACK, approved)
    # The on-page rules (RULES 112: one <main>, named tables, links that say where they are) are written by site_score_fixes into every
    # page; the reviewed copy takes them too, so the comparison is still about the copy.
    approved = site_score_fixes.finish(site_score_fixes.SITE / name, approved)
    if current_urls:
        approved = sitewide_chrome.max_offer(approved)
    # The Windows installer button each box shows a Windows visitor first (CEO, 2026-12-22): exactly the generator's two, no other link.
    boxes = content_hash.WINDOWS_BUTTON.findall(source)
    for button in boxes:
        test.assertIn(button.strip(), product_box.box("top", "/" + name.removesuffix("index.html")) + product_box.box("end", "/" + name.removesuffix("index.html")))
    source = content_hash.without_windows_box(source)
    source = site_score_fixes.finish(site_score_fixes.SITE / name, product_box.STRIP.sub("", source))
    if current_urls:
        for old, new in EXAMPLE_EDITS.get(name, ()):
            test.assertEqual(approved.count(old), 1, f"{name}: example edit does not land once: {old[:60]!r}")
            approved = approved.replace(old, new)
        for old, new in WINDOWS_ENDS.get(name, list)():
            test.assertEqual(approved.count(old), 1, f"{name}: Windows edit does not land once: {old[:60]!r}")
            approved = approved.replace(old, new)
        approved = picture_address.numbered(approved)     # each picture's address carries its own file's number (24 December 2026)
        approved = site_score_fixes.finish(site_score_fixes.SITE / name, approved)     # two links to one file: each says where it is
        if name == "best/free-video-upscaler-mac/index.html":
            for where in ("top", "end"):
                place = site_score_fixes.WHERE["en"][where]
                buy = (f'<a class="btn btn-ghost" data-track="pbox-{where}-buy" '
                       f'href="{ORIGIN}{BUY}?src=best-free-video-upscaler-mac-pbox-{where}" '
                       f'rel="nofollow" aria-label="Buy Pro, {place}">Buy Pro</a>')
                test.assertEqual(approved.count(buy), 1, f"{name}: {where} Buy link changed")
                approved = approved.replace(
                    buy, f'<span style="display:inline-flex;align-items:center;gap:.45rem;flex-wrap:wrap">'
                         f'{buy} for the whole video</span>')
    test.assertEqual(without_update_dates(offer.mask(approved)), without_update_dates(offer.mask(source)),
                     f"{name}: copy differs from reviewed page")
    return approved


def check_reviewed_page(test, name, minimum, edits=()):
    source = (ROOT / name).read_text(encoding="utf-8")
    check_reviewed_copy(test, name, source, edits, current_urls=True)
    check_page_dates(test, ROOT, name, source, minimum)


def check_answer(raw, spec):
    source_url, label, facts = spec
    matches = list(ANSWER.finditer(raw))
    assert len(matches) == 1, "expected one measured answer"
    match = matches[0]
    first_h2 = re.search(r"<h2\b", raw, re.I)
    assert first_h2 and match.end() < first_h2.start(), "answer must precede first h2"
    quick = QUICK.search(raw)
    assert quick and quick.start() < match.start() < match.end() < quick.end(), "answer must be in quick box"
    answer = visible(match.group(1))
    assert not re.search(r"[\u2013\u2014()]", answer.text), "use plain punctuation"
    # A decimal point inside a measurement is not a sentence ending.
    sentences = re.split(r"(?<=[.!?])\s+", answer.text)
    assert 2 <= len(sentences) <= 4, "answer must have two to four sentences"
    links = [(href, "".join(parts).strip()) for href, parts in answer.links]
    assert (source_url, label) in links, "missing visible source link"
    assert len(links) == 1, "each answer must link its measurement to one source"
    url = urlsplit(source_url)
    assert not url.scheme and not url.netloc and not url.query and not url.fragment
    target = (ROOT / url.path.lstrip("/") / "index.html").resolve()
    assert target.is_relative_to(ROOT) and target.is_file(), "missing local source page"
    # Exclude the new answer, including when the source is another changed page.
    source = visible(ANSWER.sub("", target.read_text(encoding="utf-8"))).text
    published = visible(git("show", f"{BASE}:{target.relative_to(ROOT).as_posix()}")).text
    figures = NUMBER.findall(answer.text)
    assert figures, "answer has no number"
    for text in (source, published):
        sourced = set(NUMBER.findall(text))
        for figure in figures:
            assert figure in sourced, f"unsourced number: {figure}"
        for fact in facts:
            assert fact in text, f"measurement missing from source: {fact}"
    for fact in facts:
        assert fact in answer.text, f"measurement missing from answer: {fact}"
    assert "M1 Ultra" in answer.text, "measurement must name its Mac"
    return match


class MeasuredAnswers(unittest.TestCase):
    def test_answers_and_controls(self):
        for name, spec in PAGES.items():
            with self.subTest(page=name):
                raw = (ROOT / name).read_text(encoding="utf-8")
                answer = check_answer(raw, spec)
                invented = answer.group().replace("</p>", " Invented result: 987654.321 seconds.</p>")
                with self.assertRaisesRegex(AssertionError, "unsourced number: 987654.321"):
                    check_answer(raw[:answer.start()] + invented + raw[answer.end():], spec)
                source_url, label, _facts = spec
                missing = answer.group().replace(f'<a href="{source_url}">{label}</a>', label)
                self.assertNotEqual(missing, answer.group(), "missing-link plant did not land")
                with self.assertRaisesRegex(AssertionError, "missing visible source link"):
                    check_answer(raw[:answer.start()] + missing + raw[answer.end():], spec)
                moved = raw[:answer.start()] + raw[answer.end():]
                moved = moved.replace("</article>", answer.group() + "</article>", 1)
                with self.assertRaisesRegex(AssertionError, "answer must precede first h2"):
                    check_answer(moved, spec)
                print(f"{name}: sourced answer passes; invented figure, missing link and late answer fail", flush=True)

    def test_existing_copy_and_dates_preserved(self):
        for name in PAGES:
            with self.subTest(page=name):
                after = (ROOT / name).read_text(encoding="utf-8")
                if name.startswith('best/'):
                    from test_head_terms_1 import check_comparison
                    check_comparison(after, 'Free AI video upscalers for Mac compared')
                    approved = git("show", f"{COMPARED}:{name}")
                    dated = next(b for b in schema.blocks(after) if b.get("@type") == "Article")
                    original = next(b for b in schema.blocks(approved) if b.get("@type") == "Article")
                    self.assertEqual(dated["datePublished"], original["datePublished"])
                # e56761a8 and 5614d4cf rewrote the upscale guide titles;
                # 15c8ef19 includes the subsequent shared page updates.
                edits = REREAD_20261201.get(name, ()) + FREE_LINE_20261223.get(name, ()) + ANSWER_STEPS_20261219.get(name, ()) + FRAMESCALE_20261230.get(name, ())
                if name in CRISP_CASE_20261208:
                    quick = '<div class="quick">'
                    edits += ((quick, CRISP_CASE_20261208[name] + '\n' + quick),)
                check_reviewed_page(self, name, "2026-11-20", edits)

    # 20 Nov 2026 (Article Studio review): the per-job scope check was removed. It diffed the whole tree against one
    # commit, so any later edit to the site would fail it; the Codex runner already enforces each job's allowed paths.


if __name__ == "__main__":
    unittest.main(verbosity=2)
