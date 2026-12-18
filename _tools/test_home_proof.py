#!/usr/bin/env python3
"""Offline checks for the home proof, shared offers and real sale countdown."""
import html
import json
import re
import subprocess

from end_sale import parse_args
import faq_jsonld
from gate_lang import Document
import landing_pages
import lang_pages
import llms_txt
from test_end_sale import site_at
import sitewide_chrome

QUESTION = "Is Crisp Video the Crisp phone app?"
ANSWER = ("No. Crisp Video is a Mac and Windows app from Kerr & Company, paid once. "
          "The Crisp photo and video app on phones is a different product from a different company.")
EYEBROW = "AI video enhancer for Mac and PC, offline"
PROOF = "Free download, about 107 MB, no email or account. Real exports, not previews. 30-day refund on Pro."
PAGES = ["/best/image-upscaler-mac/", "/best/photo-enhancer-mac/", "/how-to/restore-old-photos-mac/",
         "/tools/fit-video-to-size/", "/learn/is-it-safe-to-upload-family-videos-to-an-ai-upscaler/"]


def nodes(source):
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', source, re.S):
        data = json.loads(block)
        yield from data.get("@graph", [data])


def home_checks():
    source = llms_txt.read("/")
    visible = re.sub(r'<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>', '', source, flags=re.S)
    assert visible.count(EYEBROW) == visible.count(PROOF) == 1
    assert re.search(r'<p class="hero-eyebrow">' + re.escape(EYEBROW) + r'</p>\s*<h1', visible)
    assert '<h1 class="h-xl"><span class="setup">Crisp makes old, <span class="nowrap">low-res</span> video sharp</span><br><span class="grad">on Mac and Windows.</span></h1>' in source
    assert re.search(r'</div>\s*(?:<p class="buy-note(?: buy-promise)?">[^<]*</p>\s*)*<p class="hero-proof">' + re.escape(PROOF), source)
    for cls in ("hero-eyebrow", "hero-proof"):
        assert re.search(r'\.' + cls + r'\s*\{', source), cls + " needs a CSS rule"
    shown = faq_jsonld.visible_faq(source)
    assert shown.count((QUESTION, ANSWER)) == 1
    assert visible.count(QUESTION) == 1
    assert html.unescape(visible).count(ANSWER) == 1
    faq = next(node for node in nodes(source) if node.get("@type") == "FAQPage")
    entries = [item for item in faq["mainEntity"] if item["name"] == QUESTION]
    assert len(entries) == 1 and entries[0]["acceptedAnswer"]["text"] == ANSWER
    assert faq_jsonld.rebuild(source)[0] == source
    # The new details reader must leave the existing heading format working.
    fixture = '<article><h2>FAQ</h2><h3>Is it free?</h3><p>Yes.</p></article>'
    assert faq_jsonld.visible_faq(fixture) == [("Is it free?", "Yes.")]
    org = next(node for node in nodes(source) if node.get("@type") == "Organization")
    assert set(org["sameAs"]) == {
        "https://github.com/mattkerr09/crisp-site", "https://www.producthunt.com/products/crisp-7",
        "https://apps.microsoft.com/detail/xpdngln859ct8m", "https://alternativeto.net/software/crisp-video/",
        "https://www.saashub.com/crispvideo-app"}
    return source


def offers_checks(home):
    expected = next(node for node in nodes(home) if node.get("@type") == "SoftwareApplication")["offers"]
    assert expected == llms_txt.home_offers(llms_txt.facts())
    assert landing_pages.home(home) == home
    for lang in ("de", "es", "ja", "pt-br"):
        generator = lang_pages.LanguagePages(lang)
        source = llms_txt.read('/' + lang + '/')
        offers = next(node for node in nodes(source) if node.get("@type") == "SoftwareApplication")["offers"]
        localized_expected = llms_txt.home_offers(llms_txt.facts(), generator.price_copy(llms_txt.facts()))
        assert offers == localized_expected, lang + " offers differ from the translated sale facts"
        assert generator.pages()[llms_txt.SITE / lang / 'index.html'] == source, lang + " home is stale"


def llms_checks():
    listed = llms_txt.BEST + llms_txt.HOWTOS + llms_txt.TOOLS + llms_txt.LEARN
    for page in PAGES:
        assert listed.count(page) == 1, page
        source = llms_txt.read(page)
        description = html.unescape(re.search(r'<meta name="description" content="([^"]+)"', source)[1])
        line = llms_txt.link(page)
        assert line.startswith('- [') and llms_txt.BASE + page in line
        note = line.split('): ', 1)[1]
        assert note and '\n' not in note and description.startswith(note), page + " must use its own description"


def countdown_checks():
    script = sitewide_chrome.founding_script()
    tag = sitewide_chrome.founding_tag()
    mount = sitewide_chrome.founding_mount()
    assert not re.search(r'\bfetch\b', script)
    cases = [
        {"at": "2026-11-20T12:00Z", "text": "Sale ends in 12 days 19 hours", "ended": False},
        {"at": "2026-12-03T07:30Z", "text": "Sale ends in 30 minutes", "ended": False},
        {"at": "2026-12-03T08:00Z", "text": "", "ended": True},
    ]
    pages = []
    for name in ("index.html", "for/family-archivists/index.html"):
        source = (llms_txt.SITE / name).read_text()
        # 2026-11-20: the old-home-video page was rebuilt (job cx-20261120-0620) and its hero sale line, with the
        # countdown beside it, went; its sale line now lives only in the generated product boxes. Countdown: home only.
        if name == 'index.html':
            assert source.count('data-sale-countdown data-founding-copy hidden></span>') == 1
        if tag:
            assert source.count(tag) == 1, name + " sale script or mount differs from the generator"
            attrs = dict(re.findall(r'(data-[a-z-]+)="([^"]*)"', re.search(r'<div data-founding\b[^>]*>', source)[0]))
        else:
            assert not sitewide_chrome.has_founding_markup(source), name + " still carries founding markup"
            # The offline countdown probe still tests the script with the sale inputs.
            attrs = dict(re.findall(r'(data-[a-z-]+)="([^"]*)"', mount))
        assert '[data-sale-countdown]{' in (source if name == "index.html" else (llms_txt.SITE / 'style.css').read_text())
        body = Document(source).elements("body")[0]
        pages.append({"name": name, "attrs": attrs, "noBar": "data-no-sale-bar" in body.attrs})
    probe = r'''
const assert = require('node:assert/strict');
const vm = require('node:vm');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
function run(page, test, loading, dismissed) {
  let clock = Date.parse(test.at), tick, cleared = false, ready, bar;
  const countdown = {hidden: true, textContent: '', style: {}};
  const price = {textContent: '$9.99', getAttribute: () => '$29'};
  const note = {style: {}};
  const mount = {getAttribute: name => page.attrs[name], remove() {}};
  const style = {setProperty() {}};
  const document = {
    readyState: loading ? 'loading' : 'complete', documentElement: {style},
    querySelector: selector => selector === '[data-founding]' ? mount : null,
    querySelectorAll(selector) {
      if (selector === '[data-sale-countdown]') return [countdown];
      if (selector === '[data-launch-price]') return [price];
      if (selector === '.pbox-found, .founding-note, [data-founding-copy]') return [note, countdown];
      throw Error('Unexpected selector ' + selector);
    },
    addEventListener(event, callback) { assert.equal(event, 'DOMContentLoaded'); ready = callback; },
    createElement() {
      bar = {style: {}, isConnected: false, offsetHeight: 30,
        attachShadow() { return {querySelector() { return {addEventListener() {}}; }}; },
        remove() { this.isConnected = false; }};
      return bar;
    },
    body: {firstChild: null, hasAttribute: name => name === 'data-no-sale-bar' && page.noBar,
      insertBefore(node) {node.isConnected = true;}}
  };
  const window = {addEventListener() {},
    setInterval(callback, delay) { assert.equal(delay, 60000); tick = callback; return 1; },
    clearInterval(id) { assert.equal(id, 1); cleared = true; }};
  class ClockDate extends Date { static now() { return clock; } }
  const context = {window, document, Date: ClockDate,
    localStorage: {getItem: () => dismissed ? String(clock - 60000) : null},
    setTimeout() { throw Error('Unexpected timeout'); }};
  vm.runInNewContext(input.script, context);
  if (loading) { assert.equal(countdown.hidden, true); ready(); }
  assert.equal(countdown.hidden, test.ended);
  assert.equal(countdown.textContent, test.text);
  assert.equal(!!window.__kcFoundingEnded, test.ended);
  assert.equal(!!(bar && bar.isConnected), !test.ended && !dismissed && !page.noBar, page.name);
  if (test.ended) {
    assert.equal(price.textContent, '$29');
    assert.equal(note.style.display, 'none');
    assert.ok(!bar);
  } else {
    assert.equal(typeof tick, 'function');
    clock = Date.parse('2026-12-03T07:58:59Z'); tick();
    assert.equal(countdown.textContent, 'Sale ends in 1 minute');
    clock = Date.parse(page.attrs['data-ends']); tick();
    assert.equal(countdown.hidden, true);
    assert.equal(note.style.display, 'none');
    assert.equal(price.textContent, '$29');
    assert.ok(!bar || !bar.isConnected);
    assert.ok(cleared);
  }
}
for (const page of input.pages) for (const test of input.cases)
  for (const loading of [true, false]) for (const dismissed of [true, false])
    run(page, test, loading, dismissed);
for (const test of input.cases) console.log(test.at + ': ' + (test.ended ? 'hidden' : test.text));
console.log('Countdown: both pages, minute updates, expiry, dismissed bar and loading states passed');
'''
    subprocess.run(["node", "-e", probe], input=json.dumps({"script": script, "pages": pages, "cases": cases}),
                   text=True, check=True)


def main():
    home = home_checks()
    offers_checks(home)
    llms_checks()
    countdown_checks()
    print("Home proof: copy, FAQ, sameAs, shared offers and llms links passed")


if __name__ == "__main__":
    args = parse_args(__doc__).parse_args()
    with site_at(args.site.resolve(), args.today):
        main()
