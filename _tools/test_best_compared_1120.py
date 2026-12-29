#!/usr/bin/env python3
"""Offline comparison checks against the supplied facts for each vendor."""
from collections import Counter
from decimal import Decimal
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import faq_jsonld
from gate_price_words import Document
import gate_read_dates
import landing_pages
import offer
import page_dates
import product_box
import schema_matches_page as schema
import sitewide_chrome
import test_measured_answers as measured
import test_measured_answers_2 as round_two
import test_measured_answers_3b as round_three
from test_head_terms_1 import prose, shingles, jaccard

ROOT = Path(__file__).resolve().parents[1]
BASE = '180646dab3c113190b978a216f0cc8853035fd61'
FACTS = Path('/Users/matthewkerr/ops/research/articles/data-2026-11-20/best-pages-reads')
DAY = '20 November 2026'
OWNERSHIP = ('We make Crisp, one of the tools listed here. We describe every tool from its own pages, '
             'read on 20 November 2026, and we earn money when you buy Crisp.')
# 22 December 2026: the image upscaler page's prices were all read again, so it has its own read date, order and
# wording. Lightroom's feature page returned 403 that day, so that one row keeps its 20 November receipt.
IMAGE = 'best/image-upscaler-mac/index.html'
IMAGE_DAY = '22 December 2026'
IMAGE_OWNERSHIP = ('We make Crisp, one of the tools listed here. We describe every tool from its own pages, '
                   'with prices read on 22 December 2026, and we earn money when you buy Crisp.')
IMAGE_OLD_ROWS = {'Adobe Lightroom Classic and Camera Raw'}
SLUGS = ('free-video-upscaler-mac', 'video-compressor-for-mac', 'video-converter-for-mac',
         'image-upscaler-mac', 'photo-enhancer-mac', 'ai-video-enhancer-mac')
PAGES = ['best/index.html'] + [f'best/{slug}/index.html' for slug in SLUGS]
BANNED = re.compile(r'\b(?:best|top|winner|honest|unbiased|independent)\b|#1|our pick', re.I)
MONEY = re.compile(r'\$\s*(\d[\d,]*(?:\.\d+)?)')
MONTH = re.compile(r'\$\s*(\d[\d,]*(?:\.\d+)?)\s*(?:a month|per month|/\s*(?:mo|month))', re.I)
# Name -> research file and section heading prefix. The named headings are
# vendor-specific even where another product happens to have the same price.
VENDORS = {
    'CapCut desktop': ('video-upscalers-enhancers', '15. CapCut desktop'),
    'FFmpeg': ('video-compressors-converters', 'FFmpeg'),
    'HandBrake': ('video-compressors-converters', 'HandBrake'),
    'Media.io': ('video-upscalers-enhancers', '17. Media.io'),
    'Real-ESRGAN': ('video-upscalers-enhancers', '10. Real-ESRGAN'),
    'Video2X': ('video-upscalers-enhancers', '9. Video2X'),
    'Aiarty Video Enhancer': ('video-upscalers-enhancers', '2. Aiarty'),
    'AVCLabs Video Enhancer AI': ('video-upscalers-enhancers', '5. AVCLabs'),
    'UniFab Video Upscaler AI': ('video-upscalers-enhancers', '6. UniFab'),
    'DaVinci Resolve Studio': ('video-upscalers-enhancers', '8. DaVinci'),
    'Topaz Video': ('video-upscalers-enhancers', '1. Topaz Video'),
    'HitPaw VikPea': ('video-upscalers-enhancers', '3. HitPaw'),
    'Pixop FILE': ('video-upscalers-enhancers', '16. Pixop'),
    'Any Video Converter': ('video-compressors-converters', 'Any Video Converter'),
    'CloudConvert': ('video-compressors-converters', 'CloudConvert'),
    'FreeConvert': ('video-compressors-converters', 'FreeConvert'),
    'iMovie': ('video-compressors-converters', 'iMovie'),
    'QuickTime Player': ('video-compressors-converters', 'QuickTime Player'),
    'Shutter Encoder': ('video-compressors-converters', 'Shutter Encoder'),
    'VLC media player': ('video-compressors-converters', 'VLC media player'),
    'Permute 3': ('video-compressors-converters', 'Permute'),
    'Apple Compressor': ('video-compressors-converters', 'Apple Compressor'),
    'VideoProc Converter AI': ('video-compressors-converters', 'VideoProc Converter AI'),
    'Affinity': ('image-upscalers-photo-enhancers', 'Affinity'),
    'Apple Photos': ('image-upscalers-photo-enhancers', 'Apple Photos'),
    'darktable': ('image-upscalers-photo-enhancers', 'darktable'),
    "Let's Enhance": ('image-upscalers-photo-enhancers', "Let's Enhance"),
    'MyHeritage Photo Enhancer': ('image-upscalers-photo-enhancers', 'MyHeritage'),
    'Picsart': ('image-upscalers-photo-enhancers', 'Picsart'),
    'Upscayl Desktop': ('image-upscalers-photo-enhancers', 'Upscayl'),
    'waifu2x-ncnn-vulkan': ('image-upscalers-photo-enhancers', 'waifu2x and Real-ESRGAN'),
    'ON1 Resize AI 2026': ('image-upscalers-photo-enhancers', 'ON1 Resize AI'),
    'Pixelmator Pro': ('image-upscalers-photo-enhancers', 'Pixelmator Pro'),
    'ON1 Photo RAW 2027': ('image-upscalers-photo-enhancers', 'ON1 Resize AI'),
    'Luminar on Desktop': ('image-upscalers-photo-enhancers', 'Luminar'),
    'DxO PureRAW 6': ('image-upscalers-photo-enhancers', 'DxO PureRAW'),
    'Topaz Gigapixel': ('image-upscalers-photo-enhancers', 'Topaz Gigapixel'),
    'Adobe Lightroom Classic and Camera Raw': ('image-upscalers-photo-enhancers', 'Adobe Lightroom'),
    'Topaz Photo': ('image-upscalers-photo-enhancers', 'Topaz Photo'),
}
FREE = {'CapCut desktop', 'Crisp', 'FFmpeg', 'HandBrake', 'Media.io', 'Real-ESRGAN', 'Video2X',
        'Any Video Converter', 'CloudConvert', 'FreeConvert', 'iMovie', 'QuickTime Player',
        'Shutter Encoder', 'VLC media player', 'Affinity', 'Apple Photos', 'darktable',
        "Let's Enhance", 'MyHeritage Photo Enhancer', 'Picsart', 'Upscayl Desktop', 'waifu2x-ncnn-vulkan'}
# Sorting values are not published prices. Annual equivalents are only used
# to order monthly plans, and are calculated from the sourced billing terms.
# 1 Dec 2026: Blackmagic's page shows $295 with no sale (read 2026-12-01), so the DaVinci cell no longer shows the
# ended $236 sale and sorts at $295. Topaz Video sorts at the $299 its cell states, not the $254 sale the cell
# does not show, so the order a reader sees follows the prices a reader sees: $295 then $299.
# 28 Dec 2026: rival prices read again. UniFab's Mac lifetime sale is $84.99, HitPaw VikPea's Mac store shows $110.39
# a year and VideoProc's Mac store shows $34.95 a year, so the two that had no sort value now have one.
YEAR = {'Aiarty Video Enhancer': Decimal('79'), 'AVCLabs Video Enhancer AI': Decimal('95.96'),
        'UniFab Video Upscaler AI': Decimal('84.99'), 'DaVinci Resolve Studio': Decimal('295'),
        'Topaz Video': Decimal('299'), 'Permute 3': Decimal('4.99'), 'Apple Compressor': Decimal('49.99'),
        'ON1 Resize AI 2026': Decimal('49.99'), 'Pixelmator Pro': Decimal('49.99'),
        'ON1 Photo RAW 2027': Decimal('64.99'), 'Luminar on Desktop': Decimal('109.49'),
        'DxO PureRAW 6': Decimal('99.99'), 'Topaz Gigapixel': Decimal('19') * 12,
        'Adobe Lightroom Classic and Camera Raw': Decimal('19.99') * 12,
        'Topaz Photo': Decimal('39') * 12,
        'HitPaw VikPea': Decimal('110.39'), 'VideoProc Converter AI': Decimal('34.95')}
# Image upscaler page only (read 22 December 2026). The photo enhancer page still shows its own dated prices.
IMAGE_YEAR = {**YEAR, 'ON1 Resize AI 2026': Decimal('69.99'), 'Luminar on Desktop': Decimal('109.49'),
              'Topaz Gigapixel': Decimal('149'),
              # The Lightroom plan includes Lightroom Classic: $11.99 a month billed monthly or $119.88 a year (read 22 Dec).
              'Adobe Lightroom Classic and Camera Raw': Decimal('119.88')}


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout


def facts_for(vendor):
    folder, prefix = VENDORS[vendor]
    text = (FACTS / folder / 'FACTS.md').read_text()
    sections = re.split(r'^## ', text, flags=re.M)[1:]
    return next(s for s in sections if s.startswith(prefix))


def price_check(vendor, text):
    facts = facts_for(vendor)
    amounts = {Decimal(m.replace(',', '')) for m in MONEY.findall(facts)}
    # Captures sometimes use one dollar sign for several tab values, such
    # as AVCLabs' struck and sale figures in the same quoted price line.
    for line in facts.splitlines():
        if '$' in line and re.search(r'Price|price|plan|Plan|sale', line):
            amounts.update(Decimal(m.replace(',', '')) for m in
                           re.findall(r'(?<![\w.])\d[\d,]*\.\d{2}(?![\w.])', line))
    for amount in MONEY.findall(text):
        assert Decimal(amount.replace(',', '')) in amounts, f'unsourced {vendor} price: ${amount}'
    for amount in MONTH.findall(text):
        assert re.fullmatch(r'\d[\d,]*\.\d{2}', amount), f'monthly price needs cents: {vendor} ${amount}'


def comparison_rows(raw):
    table = re.search(r'<table\b[^>]*id="comparison"[^>]*>(.*?)</table>', raw, re.S)
    assert table, 'missing comparison table'
    body = re.search(r'<tbody>(.*?)</tbody>', table[1], re.S)
    assert body, 'missing table body'
    rows = []
    for match in re.finditer(r'<tr>(.*?)</tr>', body[1], re.S):
        cells = re.findall(r'<(?:td|th)\b[^>]*>(.*?)</(?:td|th)>', match[1], re.S)
        assert len(cells) == 6, 'each row needs six comparison criteria'
        vendor = schema.text_of(cells[0].split('<p', 1)[0])
        rows.append((vendor, cells))
    return rows


def check_table(raw):
    rows = comparison_rows(raw)
    assert len(rows) >= 10, 'need at least ten real options'
    names = [v for v, _ in rows]
    assert len(set(names)) == len(names) and names.count('Crisp') == 1
    image = '<title>Image upscalers' in raw
    free = FREE - {'Affinity'} if image else FREE
    year = IMAGE_YEAR if image else YEAR
    key = lambda n: (0 if n in free else 1 if n in year else 2,
                     Decimal(0) if n in free else year.get(n, Decimal('Infinity')), n.casefold())
    assert names == sorted(names, key=key), 'table order must follow published method'
    for vendor, cells in rows:
        receipt = cells[0]
        day = IMAGE_DAY if image and vendor not in IMAGE_OLD_ROWS else DAY
        assert f', {day}.' in schema.text_of(receipt), f'missing dated checked line: {vendor}'
        assert 'Checked on' in receipt and "'s own " in receipt
        if vendor == 'Crisp':
            assert schema.text_of(cells[1]) == 'See the price box', 'hand-written Crisp price'
            assert not MONEY.search(schema.text_of(' '.join(cells))), 'Crisp row contains a price'
        else:
            assert vendor in VENDORS, f'option without approved facts: {vendor}'
            facts = facts_for(vendor)
            for url in re.findall(r'href="([^"]+)"', receipt):
                # Video/image source files share some tools. Source links can
                # use either approved section for that same tool.
                extra = ''
                if vendor in ('FFmpeg', 'HandBrake', 'Real-ESRGAN'):
                    for folder in ('video-upscalers-enhancers', 'image-upscalers-photo-enhancers'):
                        extra += (FACTS / folder / 'FACTS.md').read_text()
                assert url in facts + extra, f'row source absent from approved facts: {vendor} {url}'
            price_check(vendor, schema.text_of(' '.join(cells)))
    return rows


def check_all_prices(raw):
    # Compare table prices plus any money in prose or receipts. Blocks have to
    # attribute a price to the most recently named vendor. Boxes are generated.
    body = product_box.STRIP.sub('', product_box.BOX.sub('', faq_jsonld.ARTICLE.search(raw)[1]))
    # The reviewed first paragraph quotes Crisp's own price as a marked, live-rendered element. Check its listed
    # price against the product box and its shown price against the master (reviewed_case), then run the vendor
    # checks on the rest of the article.
    body, paragraph = measured.reviewed_case(body)
    if paragraph:
        box = product_box.BOX.search(raw)
        price = re.search(r'data-full-price="([^"]+)"', box[0]) if box else None
        assert price and MONEY.findall(paragraph) == [price[1].removeprefix('$')]
    for match in re.finditer(r'<(p|tr|li)\b[^>]*>(.*?)</\1>', body, re.S):
        text = schema.text_of(match[2])
        mentions = sorted((m.start(), name) for name in VENDORS
                          for m in re.finditer(re.escape(name), text))
        for money in MONEY.finditer(text):
            prior = [(pos, name) for pos, name in mentions if pos < money.start()]
            assert prior, 'unattributed price: ' + text
            price_check(prior[-1][1], money[0])
        for amount in MONTH.findall(text):
            assert re.fullmatch(r'\d[\d,]*\.\d{2}', amount), 'monthly price needs cents'
    for meta in re.findall(r'<meta\b[^>]*content="([^"]*)"', raw):
        assert not MONEY.search(meta), 'price in metadata needs its own evidence check'


class ComparedPages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        landing_pages.prepare_facts()
        cls.pages = {name: (ROOT / name).read_text() for name in PAGES}

    def test_titles_disclosure_method_dates_and_copy(self):
        for name, raw in self.pages.items():
            with self.subTest(page=name):
                title = schema.text_of(re.search(r'<title>(.*?)</title>', raw)[1])
                self.assertLessEqual(len(title), 60)
                self.assertEqual(title, schema.text_of(schema.H1.search(raw)[1]))
                for block in schema.blocks(raw):
                    if block.get('@type') == 'Article':
                        self.assertEqual(block['headline'], title)
                self.assertNotRegex(title, BANNED)
                text = prose(raw)
                self.assertNotRegex(text, BANNED)
                self.assertNotRegex(text, r'[\u2013\u2014()]|\b(?:gate|Codex|job|Article Studio)\b')
                self.assertNotRegex(text, r'\b\d{4}-\d\d-\d\d(?:T\S+)?\b|\b\S+\.(?:py|html|md)\b')
                ownership = IMAGE_OWNERSHIP if name == IMAGE else OWNERSHIP
                self.assertEqual(text.count(ownership), 1)
                self.assertLess(raw.index(ownership), raw.index('<h2'))
                self.assertIn('<h2>How this comparison works</h2>', raw)
                for phrase in ('free', 'Mac', 'year', 'upload', 'alphabetical', 'not a test score',
                               'Crisp sits where that order puts it'):
                    self.assertIn(phrase, text)
                url = 'https://crispvideo.app/' + name.removesuffix('index.html')
                self.assertIn(f'<link rel="canonical" href="{url}">', raw)
                before = git('show', f'{BASE}:{name}').decode()
                old_dated = next(b for b in schema.blocks(before) if b.get('@type') in ('Article', 'CollectionPage'))
                new_dated = next(b for b in schema.blocks(raw) if b.get('@type') in ('Article', 'CollectionPage'))
                self.assertEqual(new_dated['datePublished'], old_dated['datePublished'])
                self.assertIn('published ' + page_dates._long(old_dated['datePublished']), raw)
                # 81a6e025 gave the hub the byline already on the list pages.
                byline_base = git("show", f"81a6e025:{name}").decode() if name == PAGES[0] else before
                self.assertEqual(re.search(r'<div class="updated">(.*?)published', raw)[1],
                                 re.search(r'<div class="updated">(.*?)published', byline_base)[1])
                dated = next(b for b in schema.blocks(raw) if b.get('@type') in ('Article', 'CollectionPage'))
                self.assertEqual(dated['dateModified'], page_dates.content_changed(ROOT / name))
                self.assertEqual(schema.problems(raw), [])
                if name != PAGES[0]:
                    opening = measured.ANSWER.search(raw)
                    self.assertIsNotNone(opening)
                    self.assertLess(raw.index(ownership), opening.start())
                    self.assertLess(opening.end(), raw.index('<h2'))
                    shown = measured.visible(opening[1]).text
                    self.assertTrue(2 <= len(re.split(r'(?<=[.!?])\s+', shown)) <= 4)
                    self.assertRegex(shown, r'\d')
                    self.assertTrue(measured.visible(opening[1]).links or 'claims-checked' in raw[opening.end():raw.index('<aside')])
                    self.assertNotRegex(shown, r'\b(?:crown|pick|winner)\b|best overall')
                for claim in gate_read_dates.page_claims(raw, name):
                    self.assertIsNotNone(claim.covered, claim.text)
                    read = ('2026-11-20', '2026-12-22') if name == IMAGE else ('2026-11-20',)
                    if name != IMAGE and 'Topaz' in str(claim):     # Topaz's rows were read again on 24 December 2026
                        read += ('2026-12-24',)
                    self.assertIn(claim.covered.isoformat(), read, claim.text)
                measured.check_page_dates(self, ROOT, name, raw, "2026-11-20")

    def test_tables_prices_and_negative_controls(self):
        for name, raw in self.pages.items():
            if name == PAGES[0]:
                continue
            with self.subTest(page=name):
                rows = check_table(raw)
                check_all_prices(raw)
                self.assertNotIn('Adobe Media Encoder', prose(raw))
                self.assertNotIn('Wondershare UniConverter', prose(raw))
                price_row = next((v, cells) for v, cells in rows if v != 'Crisp' and MONEY.search(cells[1]))
                vendor, cells = price_row
                planted = raw.replace(cells[1], MONEY.sub('$987654.32', cells[1]), 1)
                with self.assertRaisesRegex(AssertionError, 'unsourced .* price'):
                    check_table(planted)
                planted = raw.replace('See the price box', '$9.99 once', 1)
                with self.assertRaisesRegex(AssertionError, 'hand-written Crisp price'):
                    check_table(planted)
                planted = re.sub(r'<tr><th scope="row">.*?</tr>', '', raw, count=len(rows) - 9, flags=re.S)
                with self.assertRaisesRegex(AssertionError, 'at least ten'):
                    check_table(planted)
                first_receipt = rows[0][1][0]
                day = IMAGE_DAY if name == IMAGE else DAY
                planted = raw.replace(first_receipt, first_receipt.replace(f', {day}.', ', yesterday.'), 1)
                with self.assertRaisesRegex(AssertionError, 'dated checked line'):
                    check_table(planted)
        for name, price in (('Topaz Photo', '$39 a month'), ('CapCut desktop', '$19.99/mo')):
            if name == 'Topaz Photo':
                with self.assertRaisesRegex(AssertionError, 'needs cents'):
                    price_check(name, price)
            else:
                price_check(name, price)
        with self.assertRaisesRegex(AssertionError, 'unsourced .* price'):
            check_all_prices(self.pages[PAGES[1]].replace('</article>', '<p>Aiarty Video Enhancer costs $987654.32.</p></article>'))
        # Crisp's own price in the reviewed paragraph must be the marked element showing the master's price now.
        # The strip (its own Crisp price, checked by test_first_screen_buy_1218) sits above that paragraph since 2026-12-22.
        page = product_box.STRIP.sub('', self.pages[PAGES[1]])
        span = re.search(r'<span data-launch-price data-full-price="[^"]*">[^<]*</span>', page)
        self.assertIsNotNone(span)
        listed = offer.money(offer.amount(offer.TIMES[0]))
        other = next(p for p in (listed, '$9.50', '$13.87') if p != measured.live_price())
        for planted, message in (
                (page.replace(span[0], listed, 1), 'needs one marked Crisp price'),
                (page.replace(span[0], re.sub(r'>[^<]*<', f'>{other}<', span[0]), 1), 'the master gives')):
            self.assertNotEqual(planted, page)
            with self.assertRaisesRegex(AssertionError, message):
                check_all_prices(planted)

    def test_boxes_chrome_classes_links_and_media(self):
        css = (ROOT / 'style.css').read_text()
        for name, raw in self.pages.items():
            with self.subTest(page=name):
                path = ROOT / name
                self.assertEqual(product_box.missing(path), [])
                self.assertEqual(sitewide_chrome.missing(path), [])
                article = faq_jsonld.ARTICLE.search(raw)
                self.assertLess(article[0].index('data-pbox="top"'), len(article[0]) / 2)
                for node in Document(raw).root.walk():
                    for cls in node.attrs.get('class', '').split():
                        self.assertRegex(css + raw, r'\.' + re.escape(cls) + r'(?![\w-])', cls)
                # The reviewed first paragraph holds the one marked Crisp price outside the boxes.
                editorial, _ = measured.reviewed_case(product_box.STRIP.sub('', product_box.BOX.sub('', article[1])))
                self.assertNotIn('data-launch-price', editorial)
                self.assertNotIn('Black Friday', editorial)
                for href, _ in measured.visible(raw).links:
                    url = urlsplit(href)
                    if url.scheme or url.netloc or not url.path.startswith('/'):
                        continue
                    target = ROOT / url.path.lstrip('/')
                    self.assertTrue(target.is_file() or (target / 'index.html').is_file(), href)
                old = git('show', f'{BASE}:{name}').decode()
                media = lambda s: re.findall(r'<(?:video|source|img)\b[^>]*>', s)
                # 22 December 2026 (owner: every example shows a plain difference): the enhancer page's recording became one
                # before/after picture. Every other attribute of every video/source/img stays pinned.
                pinned = media(old)
                if name == 'best/ai-video-enhancer-mac/index.html':
                    recording = [m for m in pinned if 'demo-run' in m]
                    self.assertEqual(len(recording), 3)
                    example = [m for m in media(raw) if '/squirrel-crisp-max' in m]
                    self.assertEqual(len(example), 2)
                    at = pinned.index(recording[0])
                    pinned[at:at + 3] = example
                # 22 December 2026: our own before and after picture, the one on the photo upscaling guide, now opens the page.
                if name == IMAGE:
                    guide = (ROOT / 'how-to/upscale-a-photo-mac/index.html').read_text()
                    added = [m for m in media(guide) if '/photo-max-cat' in m]
                    self.assertEqual(len(added), 2)
                    # On a phone this page shows a tighter crop of the same picture, so Buy sits higher; its alt text fits both.
                    self.assertIn('/photo-max-cat-close-tall.jpg" width="720" height="1300"', added[0])
                    added[0] = added[0].replace('close-tall.jpg" width="720" height="1300"', 'close-mid.jpg" width="720" height="1080"')
                    added[1] = re.sub(r'alt="[^"]*"', 'alt="Close-up of a tabby cat’s eye, twice. Before: a small, squeezed photo, '
                                      'blurry and blocky. Photo Max: separate hairs, clean whiskers and a clear eye."', added[1])
                    pinned = added + pinned
                # 28 December 2026: the grain example from our own grainy photo guide. It sits further down here, so it loads when it is reached.
                if name == 'best/photo-enhancer-mac/index.html':
                    guide = (ROOT / 'how-to/fix-a-grainy-photo-mac/index.html').read_text()
                    grain = [m for m in media(guide) if '/grainy-photo-lighthouse' in m]
                    self.assertEqual(len(grain), 2)
                    grain[1] = grain[1].replace(' decoding="async"', ' loading="lazy" decoding="async"')
                    pinned = grain + pinned
                if name == 'best/free-video-upscaler-mac/index.html':
                    river = [m for m in media(raw) if '/asters-crisp-max' in m]
                    self.assertEqual(len(river), 2)
                    pinned = river + pinned
                self.assertEqual(media(raw), pinned)
                for video in re.findall(r'<video\b[^>]*>', raw):
                    self.assertIn('muted', video)
                    self.assertNotIn('autoplay', video)
        enhancer = self.pages['best/ai-video-enhancer-mac/index.html']
        self.assertIn('Starlight Sharp and HQ cannot run locally on Mac; Fast 3 can, read 24 December 2026', prose(enhancer))
        free = self.pages[PAGES[1]]
        self.assertIn('macOS only through containers, not a native Mac app', prose(free))
        # 22 Dec 2026 rewrite: the photo enhancer page no longer lists photo repairs. Both pages keep "Mac only".
        limits = {'best/image-upscaler-mac/index.html': ('For scratches, tears or coloring, use a photo editor.', 'Mac only'),
                  'best/photo-enhancer-mac/index.html': ('Mac only',)}
        for name, wanted in limits.items():
            text = prose(self.pages[name])
            for limit in wanted:
                self.assertIn(limit, text)

    def test_faqs_unique_and_generated(self):
        questions = Counter()
        for name, raw in self.pages.items():
            if name == PAGES[0]:
                continue
            shown = faq_jsonld.visible_faq(raw)
            self.assertTrue(3 <= len(shown) <= 5, name)
            self.assertEqual(faq_jsonld.rebuild(raw)[0], raw)
            self.assertEqual(schema.faq_pairs(raw), [(schema.norm(q), schema.norm(a)) for q, a in shown])
            self.assertFalse(any('best' in q.casefold() for q, _ in shown))
            questions.update(schema.norm(q) for q, _ in shown)
        self.assertTrue(all(count == 1 for count in questions.values()))
        for path in ROOT.rglob('*.html'):
            rel = path.relative_to(ROOT)
            if rel.as_posix() in PAGES or any(p.startswith(('.', '_')) or p == 'node_modules' for p in rel.parts):
                continue
            for q, _ in faq_jsonld.visible_faq(path.read_text()):
                self.assertNotIn(schema.norm(q), questions, str(rel))

    def test_measurements_and_their_limits(self):
        checks = {
            PAGES[1]: ('1.52 MB', '8.42 MB', '2.7 GB', '15.2 GB', '17.9 GB', '0.72 to 0.82',
                       '23 minutes', '7 GB', 'calculated', 'not a measured long render'),
            'best/video-compressor-for-mac/index.html': ('38.6 MB', '18.5 MB', '960×720', '46 seconds', '92.9'),
            'best/video-converter-for-mac/index.html': ('289.1', '328.5', '521.7', '0.325', '0.361', '3.017', 'M1 Ultra'),
            'best/image-upscaler-mac/index.html': ('2.6 to 5.2 seconds each', '1.0.1455', '10 October 2026', '17 seconds', '1.0.1458'),
            'best/photo-enhancer-mac/index.html': ('0.4 to 2.9 dB closer to the clean original than the Upscale photo button',
                                                  '1.0.1460', '11 October 2026', 'not a comparison against the apps'),
            'best/ai-video-enhancer-mac/index.html': ('Max results on selected clips', 'not a promise'),
        }
        for name, figures in checks.items():
            text = prose(self.pages[name])
            original = prose(git('show', f'{BASE}:{name}').decode())
            for figure in figures:
                self.assertIn(figure, text, name)
                if re.search(r'\d', figure) and figure != '10 October 2026':
                    self.assertIn(figure, original, 'measurement must exist at base')
        measured.check_answer(self.pages[PAGES[1]], measured.PAGES[PAGES[1]])

    def test_shingles_and_report(self):
        all_pages = {p.relative_to(ROOT).as_posix(): p.read_text() for p in ROOT.rglob('*.html')
                     if not any(s.startswith(('.', '_')) or s == 'node_modules' for s in p.relative_to(ROOT).parts)}
        for whole in (False, True):
            sets = {name: shingles(prose(raw, whole=whole)) for name, raw in all_pages.items()
                    if whole or faq_jsonld.ARTICLE.search(raw)}
            for name in PAGES:
                score, closest = max((jaccard(sets[name], other), label)
                                     for label, other in sets.items() if label != name)
                self.assertLess(score, .5, (name, closest, score))
                for other in PAGES:
                    if name != other:
                        self.assertLess(jaccard(sets[name], sets[other]), .40, (name, other))
                raw = self.pages[name]
                rows = comparison_rows(raw) if name != PAGES[0] else []
                position = next((i for i, (vendor, _) in enumerate(rows, 1) if vendor == 'Crisp'), 'n/a')
                title = re.search(r'<title>(.*?)</title>', raw)[1]
                print(f'{name}: {"all visible" if whole else "article prose"}; title={title}; '
                      f'rows={len(rows)}; Crisp position={position}; {len(prose(raw, whole=whole).split())} words; '
                      f'max Jaccard={score:.4f} with {closest}', flush=True)
                if not whole:
                    answer = measured.ANSWER.search(raw)
                    print('First screen: ' + (measured.visible(answer[1]).text if answer else OWNERSHIP), flush=True)

    def test_hub_sitemap(self):
        raw = self.pages[PAGES[0]]
        collection = next(b for b in schema.blocks(raw) if b.get('@type') == 'CollectionPage')['mainEntity']
        items = collection['itemListElement']
        self.assertEqual(collection['numberOfItems'], len(items))
        self.assertEqual([r['position'] for r in items], list(range(1, len(items) + 1)))
        for path in (ROOT / 'best').glob('*/index.html'):
            # 20 Nov 2026 review: redirect stubs are linked at their targets, never directly (crisp's stub test).
            if 'http-equiv="refresh"' in path.read_text(encoding='utf-8'):
                continue
            url = 'https://crispvideo.app/' + path.parent.relative_to(ROOT).as_posix() + '/'
            self.assertEqual(sum(r['url'] == url for r in items), 1)
            self.assertIn(f'href="{url}"', raw)
        before = git('show', f'{BASE}:best/index.html').decode()
        for href, _ in measured.visible(before).links:
            if '/best/' in href or '/how-to/' in href:
                stub = ROOT / href.split('crispvideo.app/')[-1].split('#')[0] / 'index.html'
                if stub.exists() and 'http-equiv="refresh"' in stub.read_text(encoding='utf-8'):
                    continue  # 20 Nov 2026 review: old stub links now point at their targets
                self.assertIn(href, raw, 'preserve old hub link')
        tree = ET.fromstring((ROOT / 'sitemap.xml').read_text())
        ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        for name in PAGES:
            url = 'https://crispvideo.app/' + name.removesuffix('index.html')
            entries = [u for u in tree.findall('s:url', ns) if u.findtext('s:loc', namespaces=ns) == url]
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0].findtext('s:lastmod', namespaces=ns), page_dates.content_changed(ROOT / name))


def main():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ComparedPages)
    # Earlier measurement mutation controls remain unchanged and in use.
    for module in (measured, round_two, round_three):
        suite.addTest(module.MeasuredAnswers('test_answers_and_controls'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    sys.exit(main())
