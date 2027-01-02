#!/usr/bin/env python3
"""Offline regressions for the buyer pages, using only stub playback and fetch."""
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import landing_pages
import llms_txt
import offer
import page_dates
import picture_address
import product_box
import sale_clock
import sitewide_chrome
import sitemap_dates
from gate_lang import Document, normal
from lang_pages import LanguagePages
import test_crisp_home_redesign
import test_pricing_batch
import test_pricing_proof_browser
import test_pricing_requirements
from test_assistant_price_refresh import run_probe
from test_end_sale import copy_site
from test_price_boundaries_1220 import original_controls
from test_pricing_batch import by_class

SITE = Path(__file__).resolve().parents[1]
DOORS = ("pricing/index.html", "download/index.html")
ARTICLE = "best/free-video-upscaler-mac/index.html"
PARTNER = "https://kerrandcompanyholdings.com/affiliates/"
CREDIT = "https://commons.wikimedia.org/wiki/File:Cat_resting_on_a_couch_(Unsplash).jpg"
IMAGES = tuple("assets/crisp-home/cats-eye-" + name + ".jpg"
               for name in ("before", "after-small", "after"))
AFTER_SALE = datetime.fromtimestamp(offer.SALES[-1]["ends"] / 1000, timezone.utc)
ON_SALE = AFTER_SALE - timedelta(milliseconds=1)
CHANGE_DAY = "2027-01-02"

# Checked against the paired engine on December 30. The fixture goes through the
# real fact reader, including its checks against the site's sale and home markup.
ENGINE = '''PRICE_USD = Decimal("19")
FOUNDING_OFF_USD = Decimal("9.01")
LAUNCH_ENDS = "2026-12-03T07:59:59Z"
FREE_EXPORT_CAP_SECONDS = 15
'''

PROOF_PROBE = r"""
const assert = require('node:assert/strict');
const {runInNewContext} = require('node:vm');
const source = require('node:fs').readFileSync(0, 'utf8');
const start = source.indexOf('function measure(page)');
assert.ok(start >= 0, 'pricing proof fixture has no measurement');
const fault = process.argv[1];
const origin = 'https://crisp.invalid';
const document = {};
let visibility;
const browser = {
  async newContext({viewport: {width, height}}) {
    let serve, media, sale, fonts, mediaLoaded = false, saleLoaded = false;
    let plantedStyle = '', padding = 0;
    visibility = node => {
      const amount = node.selector.endsWith('.pbox-amt');
      const copy = node.selector === '.pbox-export-limit';
      return {
        visibility: (amount && (fault === 'hidden amount' || plantedStyle === '.pbox-amt {visibility: hidden}')) ||
          (copy && (fault === 'hidden copy' || plantedStyle === '.pbox-export-limit {visibility: hidden}'))
          ? 'hidden' : 'visible',
        opacity: (amount && (fault === 'transparent amount' || plantedStyle === '.pbox-amt {opacity: 0}')) ||
          (node.selector === '.pricing-offer' && fault === 'transparent ancestor') ? '0' : '1',
      };
    };
    const images = Array.from({length: fault === 'missing images' ? 0 : 2}, () => ({
      get complete() { return mediaLoaded; },
      get naturalWidth() { return mediaLoaded ? 640 : 0; },
      decode: () => media,
    }));
    document.querySelector = selector => ({getBoundingClientRect() {
      const moved = fault === 'temporary movement' && mediaLoaded && !saleLoaded ? 5 : 0;
      const positions = {
        '.pbox-name': [0, 10], '.pricing-proof': width < 760 ? [0, 30] : [220, 95],
        '.pbox-price': [0, 95], '.pbox-price .pbox-amt': [0, 95], '.pbox-change': [0, 120],
        '.pbox-export-limit': [0, height - 130],
        '[data-track="pricing-page-buy"]': [0, height - 100 + moved + padding],
      };
      const [x, y] = positions[selector];
      return {x, y, width: 100, height: 16};
    }, selector, parentElement: selector.endsWith('.pbox-amt') ? {selector: '.pricing-offer'} : null});
    const page = {
      clock: {setFixedTime: async () => {}},
      async goto() {
        const request = path => serve({request: () => ({url: () => origin + path}), fulfill() {}});
        media = request('/assets/crisp-home/cats-eye-before.jpg').then(() => { mediaLoaded = true; });
        fonts = request('/fonts/dmsans-latin.woff2');
        sale = request('/sale-bar.js').then(() => { saleLoaded = true; });
        document.fonts = Object.assign([{status: 'loading', loaded: fonts}], {ready: fonts});
      },
      locator: selector => ({
        count: async () => selector === '.kc-sale' ? Number(saleLoaded) : images.length,
        waitFor: async () => { if (selector === '.kc-sale') assert.ok(saleLoaded); },
        evaluateAll: async fn => fn(images),
      }),
      evaluate: async fn => fn(),
      waitForFunction: async fn => assert.ok(fn()),
      waitForLoadState: async () => Promise.all([media, fonts, sale]),
      addStyleTag: async ({content}) => {
        if (content.startsWith('.pricing-proof')) padding = 220;
        else plantedStyle = content;
        return {evaluate: async fn => fn({remove: () => { plantedStyle = ''; }})};
      },
    };
    return {route: async (_pattern, handler) => { serve = handler; }, newPage: async () => page,
      close: () => page.waitForLoadState()};
  },
  close: async () => {},
};
runInNewContext('(async () => {' + source.slice(start) + '\n})()', {
  assert, origin, document, browser, URL, process, Date, console,
  fixtures: [{at: '2026-12-30T15:00:00Z', html: ''}], fallbackFixtures: [],
  window: {crispUpdateOffer() {}}, requestAnimationFrame: callback => callback(),
  existsSync: () => true, statSync: () => ({isFile: () => true}),
  getComputedStyle: node => visibility(node),
}).catch(error => { console.error(error.message); process.exitCode = 1; });
"""


def anchors(source):
    return Document(source).elements("a")


# These classes are display:none until the platform script can identify Windows.
WINDOWS_ONLY = {"win-btn", "fine-win", "win-only"}
INLINE_HIDDEN = re.compile(r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)"
                           r"|opacity\s*:\s*(?:0+(?:\.0+)?|\.0+)%?|content-visibility\s*:\s*hidden)"
                           r"\s*(?:!important\s*)?(?:;|$)", re.I)


def visible_nodes(node, excluded_classes):
    attrs = node.attrs
    if (node.tag in {"script", "style", "template"} or "hidden" in attrs
            or excluded_classes.intersection((attrs.get("class") or "").split())
            or INLINE_HIDDEN.search(attrs.get("style") or "")):
        return
    yield node
    for child in node.children:
        yield from visible_nodes(child, excluded_classes)


def visible_text(node, excluded_classes):
    return normal("".join(child.text() for child in visible_nodes(node, excluded_classes) if child.tag == "#text"))


@contextmanager
def generator_inputs(home, site=SITE):
    engine = home / "entitlement.py"
    engine.write_text(ENGINE)
    arms = home / "ARMS.md"
    # The December 30 registry has no body arms matching the production parser.
    # Include a control arm away from these pages to exercise that parser.
    arms.write_text("crispvideo.app | /fixture-arm/ | fixture\n")
    with ExitStack() as stack:
        for module in (landing_pages, llms_txt, sitewide_chrome, picture_address, product_box):
            stack.enter_context(patch.object(module, "SITE", site))
        stack.enter_context(patch.object(llms_txt, "ENGINE", engine))
        stack.enter_context(patch.object(sitewide_chrome, "ARMS_FILE", arms))
        stack.enter_context(patch.object(product_box, "ARMS_FILE", arms))
        yield engine


class BuyerPages(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        home = Path(stack.enter_context(TemporaryDirectory(prefix="crisp-buyer-")))
        stack.enter_context(patch.dict(os.environ, {
            "HOME": str(home), "USERPROFILE": str(home), "TMPDIR": str(home),
        }))
        self.home = home

    def test_flower_waits_for_play(self):
        source = (SITE / "index.html").read_text()
        doc = Document(source)
        flowers = by_class(doc.root, "flower-proof")
        if by_class(doc.root, "demo-video"):
            # The restored homepage has a different demo. It must not load the old flower clips.
            self.assertEqual(flowers, [])
            self.assertNotRegex(source, r"/asters-(?:before|after)(?:-poster\.jpg|\.mp4)")
        else:
            flower, = flowers
            videos = [node for node in flower.walk() if node.tag == "video"]
            self.assertEqual([node.attrs["data-src"] for node in videos],
                             ["/asters-before.mp4", "/asters-after.mp4"])
            for video in videos:
                self.assertTrue({"src", "autoplay", "poster"}.isdisjoint(video.attrs))
                self.assertEqual(video.attrs["preload"], "none")
                self.assertIn("data-poster", video.attrs)
        test_crisp_home_redesign.CrispHome("test_flower_waits_for_play").test_flower_waits_for_play()
        version = sha256((SITE / "home/home.js").read_bytes()).hexdigest()[:8]
        self.assertIn(f'src="/home/home.js?v={version}"', source)

    def test_stalled_quote_releases_all_waiters(self):
        result = run_probe("stalled")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_quote_timer_does_not_spin(self):
        result = run_probe("timer")
        self.assertEqual(result.returncode, 0, result.stderr)
        planted = run_probe("planted_timer")
        self.assertEqual(planted.returncode, 1, planted.stderr)
        self.assertIn("ended quote triggered another refresh", planted.stderr)

    def check_installers(self, source, slug, windows):
        for platform, track, expected in (
            ("Windows", f"{slug}-page-windows", windows),
            ("Mac", f"{slug}-page", llms_txt.DMG),
        ):
            links = [link for link in anchors(source) if link.attrs.get("data-track") == track]
            self.assertEqual(len(links), 2 if platform == "Windows" else 1)
            for link in links:
                self.assertIn(platform, link.text())
                self.assertEqual(link.attrs["href"], f"{llms_txt.DL_BASE}?src={track}&to={expected}")

    def check_platform_visibility(self, source, slug):
        doc = Document(source)
        box, = [n for n in doc.elements("aside") if "data-landing-box" in n.attrs]
        note = [n for n in box.walk() if "data-purchase-requirements" in n.attrs]
        self.assertEqual(len(note), 1, "show requirements beside the controls")
        default_nodes = {id(n) for n in visible_nodes(doc.root, WINDOWS_ONLY)}
        self.assertIn(id(note[0]), default_nodes, "requirements note hidden without scripts")
        default = visible_text(note[0], WINDOWS_ONLY)
        win = visible_text(note[0], {"mac-only", "win-link"})
        for words in (llms_txt.DISK_FREE, llms_txt.WIN_REQ, llms_txt.WIN_AI):
            self.assertIn(words, default, "Windows requirements missing without scripts")
            self.assertIn(words, win)
        for words in ("Apple Silicon (M1 or later)", "macOS 14.0 or later",
                      "about 4.6 GB", "Video Max", "48 GB of memory"):
            self.assertIn(words, default)
            self.assertNotIn(words, win)
        self.assertIn("optional", default.lower())
        fallback, = by_class(box, "win-link")
        dl, = [link for link in fallback.walk() if link.tag == "a"]
        self.assertIn("for Windows", dl.text())
        self.assertIn(id(dl), default_nodes, "Windows fallback installer hidden without scripts")
        mac, = [link for link in box.walk() if link.attrs.get("data-track") == slug + "-page"]
        self.assertIn(id(mac), default_nodes, "Mac installer hidden without scripts")

    def test_requirements_follow_platform(self):
        for path in DOORS:
            with self.subTest(page=path):
                source = (SITE / path).read_text()
                slug = path.split("/")[0]
                url = llms_txt.windows()["url"]
                self.check_installers(source, slug, url)
                css = (SITE / "style.css").read_text()
                self.assertIn(".win-btn,.fine-win,.win-only{display:none;}", css)
                self.assertIn(".win .pbox:has(.pbox-actions .win-btn) .win-link{display:none;}", css)
                self.assertIn(landing_pages.BUYER_PLATFORM_HEAD, source)
                self.check_platform_visibility(source, slug)
                for before, after, error in (
                    ('<span class="pc-requirements">', '<span class="pc-requirements" hidden>',
                     "Windows requirements missing without scripts"),
                    ('<span class="pc-requirements">', '<span class="pc-requirements" style="display: none">',
                     "Windows requirements missing without scripts"),
                    (f'<a data-track="{slug}-page-windows"', f'<a class="win-only" data-track="{slug}-page-windows"',
                     "Windows fallback installer hidden without scripts"),
                    ('class="win-link"', 'class="win-link win-only"',
                     "Windows fallback installer hidden without scripts"),
                ):
                    fault = source.replace(before, after, 1)
                    self.assertNotEqual(source, fault)
                    with self.assertRaisesRegex(AssertionError, error):
                        self.check_platform_visibility(fault, slug)
                with self.assertRaises(AssertionError):
                    self.check_installers(source.replace(url, llms_txt.DMG), slug, url)

        with generator_inputs(self.home) as engine, sale_clock.at(ON_SALE):
            facts = llms_txt.facts()
            self.assertEqual(facts["price"] * 100, offer.APPS["crisp"][1])
            self.assertEqual(facts["cap"], 15)
            engine.write_text(ENGINE.replace('2026-12-03T07:59:59Z', '2026-12-04T07:59:59Z'))
            with self.assertRaisesRegex(SystemExit, "reviewed sale ends .* LAUNCH_ENDS"):
                landing_pages.box("pricing-page", True, platform_swap=True)
            engine.write_text(ENGINE)
            script = landing_pages.BUYER_PLATFORM_HEAD.removeprefix("<script>").removesuffix("</script>")
            probe = r"""
const assert = require('node:assert/strict');
const {runInNewContext} = require('node:vm');
for (const [userAgent, maxTouchPoints, expected] of [
  ['Windows NT 10.0; Win64; x64', 0, ['js', 'win']],
  ['Macintosh; Intel Mac OS X', 0, ['js', 'mac']],
  ['Macintosh; Intel Mac OS X', 5, ['js', 'handheld']],
  ['', 0, ['js']]
]) {
  const actual = [];
  runInNewContext(process.argv[1], {navigator: {userAgent, maxTouchPoints},
    document: {documentElement: {classList: {add: c => actual.push(c)}}}});
  assert.deepEqual(actual, expected);
}
"""
            subprocess.run(["node", "-e", probe, script], cwd=SITE, check=True, timeout=10)
        requirements = test_pricing_requirements.PricingRequirements()
        requirements.test_requirements_below_buy_match_the_download_page()
        requirements.test_windows_only_sees_applicable_requirements()
        requirements.test_mac_only_sees_applicable_fine_print()
        read_page = test_pricing_requirements.read_page
        pricing = (SITE / DOORS[0]).read_text()
        wrong = pricing.replace("Allow " + llms_txt.DISK_FREE,
                                "Allow about 4.6 GB free disk space (more for long videos)", 1)
        self.assertNotEqual(pricing, wrong)

        def mismatched_page(path):
            if path == DOORS[0]:
                return test_pricing_requirements.Document(wrong).root
            return read_page(path)

        with patch.object(test_pricing_requirements, "read_page", side_effect=mismatched_page):
            with self.assertRaisesRegex(AssertionError, llms_txt.DISK_FREE.split(" (")[0]):
                requirements.test_requirements_below_buy_match_the_download_page()

    def test_buyer_platform_switch_matches_home(self):
        scripts = {}
        for path in ("index.html", *DOORS):
            source = (SITE / path).read_text()
            switch = re.search(r"<script>(document\.documentElement\.classList\.add\('js'\);.*?)</script>", source, re.S)
            self.assertIsNotNone(switch, path)
            layout_styles = re.search(r'<link rel="stylesheet"|<style>', source)
            self.assertIsNotNone(layout_styles, path)
            self.assertLess(switch.start(), layout_styles.start(), path)
            scripts[path] = switch[1]
        probe = r"""
const assert = require('node:assert/strict');
const {runInNewContext} = require('node:vm');
const scripts = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const cases = [
  [{userAgent: '', userAgentData: {platform: 'Windows'}}, ['js', 'win']],
  [{userAgent: '', userAgentData: {platform: 'macOS'}}, ['js', 'mac']],
  [{userAgent: 'Android', userAgentData: {platform: 'Windows'}}, ['js', 'handheld']],
  [{userAgent: 'Macintosh', maxTouchPoints: 5}, ['js', 'handheld']],
  [{userAgent: 'Windows NT 10.0'}, ['js', 'win']],
  [{userAgent: 'Macintosh'}, ['js', 'mac']],
  [{userAgent: ''}, ['js']],
];
for (const [path, script] of Object.entries(scripts)) for (const [navigator, expected] of cases) {
  const actual = [];
  runInNewContext(script, {navigator,
    document: {documentElement: {classList: {add: token => actual.push(token)}}}});
  assert.deepEqual(actual, expected, `${path}: ${JSON.stringify(navigator)}`);
}
"""
        result = subprocess.run(["node", "-e", probe], input=json.dumps(scripts), cwd=SITE,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in DOORS:
            self.assertEqual(scripts[path], scripts["index.html"], path)

    def test_translated_doors_keep_their_platform_switch(self):
        with generator_inputs(self.home), sale_clock.at(ON_SALE):
            for locale in ("de", "es", "pt-br", "ja"):
                pages = LanguagePages(locale, SITE)
                rendered = pages.pages()
                self.assertEqual(len(pages.FULL_PAGES), 2, locale)
                for name in pages.FULL_PAGES:
                    with self.subTest(page=name):
                        path = SITE / name
                        source = rendered[path]
                        self.assertEqual(source.count(landing_pages.WINDOWS_HEAD), 1)
                        self.assertEqual(source.count(landing_pages.BUYER_PLATFORM_HEAD), 0)
                        self.assertEqual(source, path.read_text())

    def test_whole_video_and_proof_stay_beside_buy(self):
        batch = test_pricing_batch.PricingBatch()
        batch.cap = 15
        for path in DOORS:
            slug = path.split("/")[0]
            source = (SITE / path).read_text()
            for when in (ON_SALE, AFTER_SALE):
                for bundle in (True, False):
                    with self.subTest(page=slug, sale=when == ON_SALE, bundle=bundle):
                        html = offer.render_html(source, when)
                        if not bundle:
                            html = re.sub(r'<p class="lede"><a [^>]*data-track="pricing-page-bundle".*?</a></p>', "", html)
                        batch.check_export_copy(html, slug + "-page-buy")
                        batch.check_phone_card(html)
                        doc = Document(html)
                        row, = by_class(doc.root, "pbox-actions")
                        tracks = [n.attrs["data-track"] for n in row.children if n.tag == "a"]
                        buy, installer = slug + "-page-buy", slug + "-page"
                        self.assertEqual(tracks, [slug + "-page-windows"] +
                                         ([buy, installer] if slug == "pricing" else [installer, buy]))
                        bundle_links = [a for a in doc.elements("a") if a.attrs.get("data-track") == "pricing-page-bundle"]
                        self.assertEqual(len(bundle_links), int(slug == "pricing" and bundle))
                        buy_node, = [a for a in doc.elements("a") if a.attrs.get("data-track") == buy]
                        self.assertTrue(all(buy_node.start < link.start for link in bundle_links))
                        if slug == "pricing":
                            batch.check_photo(html)
                        else:
                            self.assertFalse(by_class(doc.root, "pricing-proof"))
        batch.check_article_copy((SITE / ARTICLE).read_text())

    def test_pricing_proof_detects_hidden_amount_and_early_movement(self):
        for fault, message in (("", ""), ("hidden amount", "amount off the first screen"),
                               ("transparent amount", "amount off the first screen"),
                               ("transparent ancestor", "amount off the first screen"),
                               ("hidden copy", "copy off the first screen"),
                               ("temporary movement", "after images and fonts: buy moved"),
                               ("missing images", "expected two proof images")):
            with self.subTest(fault=fault):
                result = subprocess.run(["node", "-e", PROOF_PROBE, fault],
                                        input=test_pricing_proof_browser.SCRIPT,
                                        capture_output=True, text=True, timeout=10, cwd=SITE)
                if fault:
                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn(message, result.stderr)
                else:
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.count("image and sale-bar load kept their positions"), 4)

    def test_partner_footer_survives_chrome_refresh(self):
        original = (SITE / "index.html").read_text()
        footer, = Document(original).elements("footer")
        block, = [node for node in footer.walk() if "data-kco" in node.attrs]
        expected = {"href": PARTNER, "rel": "nofollow noopener"}
        self.assertEqual([link.attrs for link in anchors(original) if link.attrs.get("href") == PARTNER], [expected])
        self.assertNotIn(PARTNER, original[block.start:block.end])
        self.assertIn("Earn with us", footer.text())
        copy = self.home / "index.html"
        stale = original.replace(sitewide_chrome.KCO, sitewide_chrome.KCO.replace(">Facts</a>", ">Old facts</a>"), 1)
        self.assertNotEqual(stale, original)
        copy.write_text(stale)
        state = self.home / "_tools" / "december_prices.json"
        state.parent.mkdir()
        shutil.copyfile(SITE / "_tools" / state.name, state)
        with generator_inputs(self.home, site=self.home), sale_clock.at(ON_SALE):
            self.assertTrue(sitewide_chrome.apply(copy))
            self.assertFalse(sitewide_chrome.apply(copy))
        self.assertEqual(copy.read_text(), original)

    def check_exact_links(self):
        pages = {name: (SITE / name).read_text() for name in ("index.html", DOORS[0])}
        # The focused fixture passes the anchor comparisons and reaches the
        # route totals, which the full inventory checks in LegalAssetStamps.
        with self.assertRaisesRegex(AssertionError, r"^\(Counter\("):
            original_controls(pages)
        for page, href in (("index.html", PARTNER), (DOORS[0], CREDIT), (DOORS[0], "/download/")):
            source = pages[page]
            links = [a for a in anchors(source) if a.attrs.get("href") == href]
            self.assertEqual(len(links), 1, f"{page}: one {href} link")
            anchor, = links
            element = source[anchor.start:anchor.end]
            for wrong in ("", element + element, element.replace(href, "/wrong/")):
                with self.assertRaisesRegex(AssertionError, "home links|link was added|link lost|more links lost"):
                    original_controls({**pages, page: source[:anchor.start] + wrong + source[anchor.end:]})

    def test_expected_links_and_sale_fixture(self):
        with self.subTest("exact links"):
            # Bound the history reads inside the existing whole-site guard.
            result = subprocess.run(
                [sys.executable, "-B", "-c",
                 "from test_buyer_pages import BuyerPages; BuyerPages().check_exact_links()"],
                cwd=SITE / "_tools", capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        with self.subTest("copy and missing image"):
            source = self.home / "source"
            copy = self.home / "copy"
            for name in ("og.png", *IMAGES):
                path = source / name
                path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(SITE / name, path)
            copy_site(source, copy)
            for name in ("og.png", *IMAGES):
                self.assertEqual((copy / name).read_bytes(), (source / name).read_bytes())
            (source / IMAGES[-1]).unlink()
            missing = self.home / "missing"
            copy_site(source, missing)
            with patch.object(picture_address, "SITE", missing):
                with self.assertRaises(FileNotFoundError) as failure:
                    landing_pages.pricing_proof()
                self.assertEqual(Path(failure.exception.filename), missing / IMAGES[-1])

    def check_generated_door(self, source, variants, name):
        # Match the published offer slot before rendering. Rendering a stale or
        # incorrect amount first would silently repair it and mask the fault.
        state = [when for when in variants if offer.stale_guard(when).rstrip() in source]
        self.assertEqual(len(state), 1, f"{name}: missing or unexpected published offer slot")
        self.assertEqual(source, variants[state[0]], f"{name}: checked-in HTML differs from the generator")

    def test_generators_repeat_and_dates_agree(self):
        self.assertIsNotNone(offer.window(ON_SALE, "crisp"))
        self.assertIsNone(offer.window(AFTER_SALE, "crisp"))
        variants = {name: {} for name in DOORS}
        guide = self.home / ARTICLE
        guide.parent.mkdir(parents=True)
        article = (SITE / ARTICLE).read_text()
        with generator_inputs(self.home):
            for when in (ON_SALE, AFTER_SALE):
                with self.subTest(when=when), sale_clock.at(when):
                    first = landing_pages.pages()
                    second = landing_pages.pages()
                    for name in DOORS:
                        html = first[SITE / name]
                        self.assertEqual(html, second[SITE / name])
                        amount, = by_class(Document(html).root, "pbox-amt")
                        self.assertEqual(amount.text(), offer.money(offer.amount(when)))
                        variants[name][when] = html
                    guide.write_text(offer.render_html(article, when))
                    with patch.object(product_box, "SITE", self.home):
                        self.assertFalse(product_box.apply(guide))
                        self.assertFalse(product_box.apply(guide))

        for name, expected in variants.items():
            source = (SITE / name).read_text()
            self.check_generated_door(source, expected, name)
            for when, html in expected.items():
                with self.subTest(page=name, when=when):
                    self.check_generated_door(html, expected, name)
                    amount, = by_class(Document(html).root, "pbox-amt")
                    wrong = html[:amount.open_end] + "$0.01" + html[amount.close_start:]
                    self.assertNotEqual(wrong, html)
                    with self.assertRaisesRegex(AssertionError, "checked-in HTML differs"):
                        self.check_generated_door(wrong, expected, name)

        result = subprocess.run(
            [sys.executable, "-B", "-c", "from test_buyer_pages import BuyerPages; BuyerPages().check_dates()"],
            cwd=SITE / "_tools", capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def check_dates(self):
        affected = ("", "pricing/", "download/", "best/free-video-upscaler-mac/")
        pages = {sitemap_dates.PREFIX + slug: SITE / slug / "index.html" for slug in affected}
        with patch.object(page_dates, "utc_today_iso", return_value=CHANGE_DAY):
            dates = {page: sitemap_dates.last_changed(page) for page in pages.values()}
        for page, date in dates.items():
            self.assertTrue(date, page)
            source = page.read_text()
            declared = page_dates.MODIFIED.findall(source)
            if page in (SITE / "index.html", SITE / ARTICLE):
                self.assertIn(date, declared, page)
            if page == SITE / ARTICLE:
                self.assertIsNotNone(page_dates.BYLINE_UPDATED.search(source), page)
            self.assertTrue(all(day == date for day in declared), page)
            self.assertEqual(page_dates.rewrite(source, date), (source, ""), page)
        sitemap = (SITE / "sitemap.xml").read_text()
        rows = [(node.findtext("{*}loc"), node.findtext("{*}lastmod"))
                for node in ElementTree.fromstring(sitemap) if node.findtext("{*}loc") in pages]
        self.assertEqual(len(rows), len(pages))
        self.assertEqual(dict(rows), {loc: dates[page] for loc, page in pages.items()})
        for _ in range(2):
            output, changed = sitemap_dates.rewrite(sitemap, page_at=pages.get, changed_on=dates.get)
            self.assertEqual(changed, [])
            self.assertEqual(output, sitemap)


if __name__ == "__main__":
    unittest.main()
