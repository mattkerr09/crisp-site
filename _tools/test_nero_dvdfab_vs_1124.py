#!/usr/bin/env python3
"""Check the dated Nero and DVDFab comparisons and their discovery links."""
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

from faq_jsonld import visible_faq
from gate_price_words import Document, Node, normal
from gate_read_dates import sentences
import llms_txt
from schema_matches_page import blocks, problems, text_of, visible
import sitewide_chrome

SITE = Path(__file__).resolve().parents[1]
BASE = 'https://crispvideo.app/'
PAGES = {
    'nero-ai-video-upscaler-alternative': {
        'sources': {
            'https://pcai.nero.com/video-upscaler',
            'https://store.nero.com/order/checkout.php?PRODS=51479181',
        },
        'prices': {'84.95', '195.00', '63.71', '9.99', '19.99', '99.99'},     # the Mac App Store app, read 24 December 2026
    },
    'dvdfab-enlarger-ai-alternative': {
        'sources': {
            'https://www.dvdfab.cn/enlarger-ai.htm',
            'https://unifab.ai/ai-video-enhancer-online.htm',
            'https://unifab.ai/video-upscaler.htm',
            'https://unifab.ai/unifab.htm',
        },
        'prices': {'84.99', '129.99', '103.99', '319.99', '229.99'},
    },
}
MONEY = re.compile(r'\$\s*(\d+(?:\.\d+)?)')
FORBIDDEN = r'16K|colou?ri[sz](?:e|es|ing|ation)|SDR to HDR|face[- ]enhancement|face model'


# The master's markers that render Crisp's price or offer sentence (offer.py); the generated blocks that write them
# are scripts and styles, which the walk below already skips.
MARKERS = ('data-launch-price', 'data-crisp-offer-line', 'data-sale-offer', 'data-bundle-price')


def guarded_node(node):
    return (any(marker in node.attrs for marker in MARKERS)
            or 'pbox-found' in (node.attrs.get('class') or '').split())


def unguarded_prices(source, reference):
    """Only the reference's exact marked prices, offer lines and sale note may carry our price."""
    reference_doc = Document(reference)
    approved = [(node.tag, node.attrs, normal(node.text()))
                for node in reference_doc.root.walk() if guarded_node(node)]
    change_sentences = set(sentences(llms_txt.change_note(llms_txt.facts())))
    found = []

    def walk(node):
        if node.tag == 'style' or (node.tag == 'script' and node.attrs.get('type') != 'application/ld+json'):
            return
        if guarded_node(node):
            assert (node.tag, node.attrs, normal(node.text())) in approved, 'Price markup differs from the reference'
            return
        for key in ('content', 'title', 'alt', 'aria-label'):
            found.extend(MONEY.findall(node.attrs.get(key) or ''))
        for child in node.children:
            if isinstance(child, Node):
                walk(child)
            else:
                for sentence in sentences(child):
                    if sentence not in change_sentences:
                        found.extend(MONEY.findall(sentence))

    walk(Document(source).root)
    return set(found)


def check_capabilities(source):
    """Reject positive Crisp claims in prose and in its own table column."""
    affirmative = re.compile(
        r'\bCrisp(?: Pro)?\s+(?:(?:also|now|can)\s+)*'
        r'(?:does|offers?|supports?|includes?|has|writes?|outputs?|exports?|converts?|colourises?|colorizes?)'
        r'\s+(?!no\b|not\b)[^.!?;:]{0,100}(?:' + FORBIDDEN + r')', re.I)
    prose = re.sub(r'<h[1-6]\b[^>]*>.*?</h[1-6]>', '', source, flags=re.S | re.I)
    assert not affirmative.search(visible(prose)), 'Unsupported positive Crisp claim'
    doc = Document(source)
    for row in (node for node in doc.root.walk() if node.tag == 'tr'):
        cells = [child for child in row.children if isinstance(child, Node) and child.tag in {'th', 'td'}]
        if len(cells) != 3 or cells[1].tag != 'td':
            continue
        ours = normal(cells[1].text())
        if re.search(FORBIDDEN, ours, re.I):
            assert re.search(r'\b(?:no|none|does not)\b', ours, re.I), 'Unsupported capability in Crisp column'


class NeroDvdfabComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {slug: (SITE / 'vs' / slug / 'index.html').read_text() for slug in PAGES}
        cls.reference = (SITE / 'vs/unifab-alternative-mac/index.html').read_text()
        cls.hub = (SITE / 'vs/index.html').read_text()
        cls.llms = (SITE / 'llms.txt').read_text()

    def test_pages_are_discoverable(self):
        schema = next(item for item in blocks(self.hub) if item.get('@type') == 'CollectionPage')['mainEntity']
        items = schema['itemListElement']
        self.assertEqual(schema['numberOfItems'], len(items))
        self.assertEqual([item['position'] for item in items], list(range(1, len(items) + 1)))
        self.assertIn('Twenty-seven comparisons', self.hub)
        namespace = {'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        sitemap_urls = [node.text for node in ET.parse(SITE / 'sitemap.xml').findall('sm:url/sm:loc', namespace)]
        for slug in PAGES:
            with self.subTest(page=slug):
                url = BASE + 'vs/' + slug + '/'
                self.assertIn('href="' + url + '"', self.hub.split('<body>', 1)[1])
                self.assertEqual(sum(item['url'] == url for item in items), 1)
                self.assertEqual(sitemap_urls.count(url), 1)
                self.assertIn('](' + url + '):', self.llms)

    def test_sources_and_read_date_beside_rival(self):
        for slug, source in self.pages.items():
            with self.subTest(page=slug):
                header = re.search(r'<thead>(.*?)</thead>', source, re.S)[1]
                day = {'dvdfab-enlarger-ai-alternative': '23 December 2026', 'nero-ai-video-upscaler-alternative': '23 December 2026'}.get(slug, '24 November 2026')
                self.assertIn('Read on ' + day, header)
                receipt = re.search(r'<p class="price-receipts">(.*?)</p>', source, re.S)[1]
                self.assertIn('read on ' + day, receipt)
                for url in PAGES[slug]['sources']:
                    self.assertIn('href="' + url + '"', header)
                    self.assertIn('href="' + url + '"', receipt)

    def test_nero_platform_prices_and_wins(self):
        page = self.pages['nero-ai-video-upscaler-alternative']
        shown = visible(page)
        for phrase in ('windows 10/11, 64-bit', 'mac app store app', 'us$84.95 a year', 'us$195.00', '1 pc', 'renews automatically',
                       'what nero adds', '120 fps', 'face enhancement', '7-day free trial', 'saved presets',
                       'so 30 fps reaches 120', 'make it 120 fps'):
            self.assertIn(phrase, shown)

    def test_dvdfab_redirect_and_separate_products(self):
        page = self.pages['dvdfab-enlarger-ai-alternative']
        answer = text_of(re.search(r'<p class="lede">(.*?)</p>', page, re.S)[1])
        self.assertRegex(answer, r"DVDFab's Enlarger AI page now redirects to UniFab's online AI video enhancer")
        shown = visible(page)
        for phrase in ('now sends enlarger ai visitors to unifab', 'what unifab adds', '16k', '30-day trial',
                       'three trials per feature', '5 computers', 'files deleted within 3 days',
                       'your own gpu or unifab cloud', 'fabcloud credits'):
            self.assertIn(phrase, shown)

    def test_price_markup_has_no_unguarded_crisp_price(self):
        tag = sitewide_chrome.founding_tag()
        for slug, page in self.pages.items():
            with self.subTest(page=slug):
                self.assertEqual(unguarded_prices(page, self.reference), PAGES[slug]['prices'])
                if tag:
                    self.assertIn(re.search(r'<div data-founding[^>]*></div>', self.reference)[0], page)
                else:
                    self.assertFalse(sitewide_chrome.has_founding_markup(self.reference))
                    self.assertFalse(sitewide_chrome.has_founding_markup(page))
                for location in ('top', 'end'):
                    self.assertIn('data-pbox="' + location + '"', page)

    def test_no_unsupported_crisp_capabilities(self):
        for slug, page in self.pages.items():
            with self.subTest(page=slug):
                check_capabilities(page)
                self.assertIn('Crisp does not', page)

    def test_scale_limits_and_platform_caveat(self):
        for slug, page in self.pages.items():
            with self.subTest(page=slug):
                scale = page.split('<h2>What 16x means in Crisp</h2>', 1)[1].split('<h2>', 1)[0]
                for phrase in ('16x', 'pixels, not detail', '80 megapixels', '640x480', '7680x4320',
                               '160x120', '2560x1920', '8 seconds', 'M1 Ultra', '1.0.2193'):
                    self.assertIn(phrase, scale)
                self.assertIn('on other PCs Crisp makes a standard upscale, not AI.', page)
                self.assertIn('macOS 14', page)
                self.assertIn('Apple Silicon', page)

    def test_metadata_and_faq_match_visible_page(self):
        for slug, page in self.pages.items():
            with self.subTest(page=slug):
                self.assertEqual(problems(page), [])
                url = BASE + 'vs/' + slug + '/'
                self.assertIn('<link rel="canonical" href="' + url + '">', page)
                self.assertIn('<meta property="og:url" content="' + url + '">', page)
                faq = next(item for item in blocks(page) if item.get('@type') == 'FAQPage')['mainEntity']
                self.assertEqual([(q['name'], q['acceptedAnswer']['text']) for q in faq], visible_faq(page))
                self.assertGreaterEqual(len(faq), 3)
                self.assertNotIn('\u2013', page)
                self.assertNotIn('\u2014', page)

    def test_unifab_refresh_is_consistent(self):
        for phrase in ('23 tools', 'US$319.99', 'US$229.99', '5 computers'):
            self.assertIn(phrase, self.reference)
            self.assertIn(phrase, self.llms)       # llms.txt's line is generated from the page's description
        self.assertIn('read on 24 November 2026', self.reference)
        for stale in ('17 tools', '17-tool', '17-in-1', '19 tools', '$219.99', '$319 once', '$319 buys'):
            self.assertNotIn(stale, self.reference)

    def test_price_guard_rejects_plain_or_changed_price(self):
        page = self.pages['nero-ai-video-upscaler-alternative']
        changed = page.replace('</article>', '<p>Crisp costs $29 once.</p></article>')
        self.assertNotEqual(unguarded_prices(changed, self.reference), PAGES['nero-ai-video-upscaler-alternative']['prices'])
        price = llms_txt.facts()['price']
        anchor = f'data-full-price="{llms_txt.money(price)} once."'
        self.assertIn(anchor, page)
        with self.assertRaises(AssertionError):
            unguarded_prices(page.replace(anchor, f'data-full-price="{llms_txt.money(price + 1)} once."'), self.reference)
        # The offer line is a marked element: unmarked, it is a plain Crisp price; marked but different, it
        # no longer matches the reference.
        line = re.search(r'<p class="pbox-change" data-crisp-offer-line[^>]*>[^<]*</p>', page)[0]
        unmarked = page.replace(line, '<p class="pbox-change">50% off, only $14.50 until December 24.</p>', 1)
        self.assertNotEqual(unguarded_prices(unmarked, self.reference), PAGES['nero-ai-video-upscaler-alternative']['prices'])
        changed = page.replace(line, '<p class="pbox-change" data-crisp-offer-line>50% off, only $1.23 until December 24.</p>', 1)
        with self.assertRaises(AssertionError):
            unguarded_prices(changed, self.reference)

    def test_capability_guard_rejects_positive_claims(self):
        page = self.pages['dvdfab-enlarger-ai-alternative']
        for claim in ('Crisp writes 16K video.', 'Crisp offers colourising.',
                      'Crisp supports SDR to HDR.', 'Crisp has a face model.'):
            with self.subTest(claim=claim), self.assertRaises(AssertionError):
                check_capabilities(page.replace('</article>', '<p>' + claim + '</p></article>'))


if __name__ == '__main__':
    unittest.main()
