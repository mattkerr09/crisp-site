#!/usr/bin/env python3
"""Offline launch-price regressions: generator and browser expiry, dates and checkout links."""
from datetime import timedelta
import json
import re
import subprocess

import de_pages
import landing_pages
import llms_txt
import product_box
import new_pages
import pages_learn
import thankyou_xsell
from end_sale import parse_args
from lang_pages import LanguagePages
import sale_clock
import offer
from test_december_prices import approved_change_copies
from test_end_sale import site_at


def shipped_surfaces(active):
    """Every visible sale sentence must have a browser expiry path."""
    from gate_price_words import Document, normal
    import sitewide_chrome
    home_mount = next((node.attrs for node in Document(llms_txt.read('/')).root.walk()
                       if 'data-founding' in node.attrs), None)
    if active:
        assert home_mount is not None, 'home has no sale mount'
    approved = approved_change_copies(llms_txt.facts())
    surfaces = []
    for path in sorted(llms_txt.SITE.rglob('index.html')):
        if '_tools' in path.parts:
            continue
        source = path.read_text()
        if not active:
            with sale_clock.at(sale_clock.parse("2026-12-03T08:00:00Z")):
                source = offer.render_html(source, sale_clock.now())
        doc = Document(source)

        def check(node, protected=False, in_body=False):
            in_body = in_body or node.tag == 'body'
            protected = protected or bool(
                {'data-launch-price', 'data-until', 'data-founding-copy'} & node.attrs.keys()
                or {'pbox-found', 'founding-note'} & set((node.attrs.get('class') or '').split()))
            if node.tag in {'script', 'style'}:
                return
            for child in node.children:
                if isinstance(child, str):
                    assert not (in_body and 'Black Friday' in child and not protected), (
                        f'{path.relative_to(llms_txt.SITE)}: sale text has no expiry switch')
                else:
                    check(child, protected, in_body)

        check(doc.root)
        prices = [dict(text=normal(node.text()), full=node.attrs['data-full-price'])
                  for node in doc.root.walk() if 'data-launch-price' in node.attrs]
        # The approved price change has its own build cutoff. Probe the founding prices here.
        prices = [price for price in prices if price['text'] not in approved]
        mount = next((node.attrs for node in doc.root.walk() if 'data-founding' in node.attrs), None)
        localized_expiry = 'data-price-ends' in source
        if active and mount:
            assert mount == home_mount, f'{path}: sale mount differs from home'
            tag = sitewide_chrome.founding_tag()
            assert tag and tag in source, f'{path}: sale script or mount differs from the generator'
        if not active:
            assert not sitewide_chrome.has_founding_markup(source), f'{path}: founding markup after the sale'
        if prices:
            if active:
                assert mount or localized_expiry
            else:
                assert all(p['text'] == p['full'] for p in prices), f'{path}: stale static price'
            no_bar = any('data-no-sale-bar' in n.attrs for n in doc.root.walk() if n.tag == 'body')
            surfaces.append(dict(name=str(path.relative_to(llms_txt.SITE)), prices=prices, mount=mount,
                                 noBar=no_bar, localizedExpiry=localized_expiry))
    return surfaces


def main():
    landing_pages.prepare_facts()
    facts = llms_txt.facts()
    end = sale_clock.parse(facts['ends'])
    shipped_active = llms_txt.founding_live(facts)
    assert llms_txt.offer_last_day(facts) == 'through December 2'
    assert llms_txt.future_day(facts) == 'December 3'
    assert de_pages.last_day(facts['ends']) == '2. Dezember'
    assert de_pages.future_day(facts['ends']) == '3. Dezember'
    actions = None
    # The sale is on through its last second (the master's endEdge), so the generators switch at end + 1 s.
    last = end + timedelta(seconds=1)
    for instant in (end - timedelta(seconds=1), end, last - timedelta(milliseconds=1), last,
                    last + timedelta(seconds=1)):
        active = instant < last
        with sale_clock.at(instant):
            languages = [LanguagePages(lang) for lang in ('de', 'ja', 'pt-br', 'es')]
            boxes = (product_box.box('top', '/test/'), landing_pages.box('test', False),
                     *(gen.box(gen.lang + '-test', f=facts) for gen in languages))
            for i, box in enumerate(boxes):
                amount = llms_txt.money if i < 2 else languages[i - 2].words.money
                once = 'once' if i < 2 else languages[i - 2].words.BOX['once']
                # After the founding offer the Crisp price is the master's amount at the same clock.
                price = facts['now'] if active else offer.amount(sale_clock.now())
                assert re.search(r'class="pbox-amt"[^>]*>' + re.escape(amount(price))
                                 + r'</span> ' + re.escape(once) + r'(?:<span class="pbox-split">|</p>)', box)
                assert ('class="pbox-found"' in box) == active
                assert 'FOUNDING' not in box
                assert 'data-launch-price' in box
            links = [re.findall(r'<a\b[^>]*>', box) for box in boxes]
            if actions is None:
                actions = links
            else:
                assert links == actions, 'expiry changed a checkout link or tracking'
            rendered = new_pages.build(pages_learn.PAGES[0])
            assert ("Black Friday sale" in rendered) == active
            for copy in (llms_txt.price_copy(facts), landing_pages.bundle_copy(),
                         *(gen.price_copy(facts) for gen in languages), *(gen.bundle() for gen in languages)):
                assert ('Black Friday' in copy) == active
            offers = llms_txt.pro_offers(facts)
            assert len(offers) == (2 if active else 1)
            assert offers[-1]['price'] == f"{facts['price']:.2f}"
    _, note = llms_txt.page_meta('/vs/aiarty-video-enhancer-alternative-mac/')
    # The llms.txt summary must include the regular-price sentence after the sale line.
    assert note.endswith(llms_txt.price_short(facts)), 'llms.txt cut off the price sentence from metadata'
    # Execute the real scripts with a small DOM stub. No browser, network, app or sound.
    probe = r'''
const vm = require('node:vm');
const {script, german, xsellScript, xsell, end, surfaces, active} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
for (const now of [end - 1, end, end + 1]) {
  const prices = [{textContent: '$9.99', getAttribute: k => k === 'data-full-price' ? '$29' : new Date(end).toISOString()}];
  const notes = [{style: {}}];
  const countdowns = [{textContent: '', hidden: true}];
  const root = {innerHTML: '', querySelector: () => ({addEventListener() {}})};
  const mount = {getAttribute: k => ({'data-ends': new Date(end).toISOString(), 'data-now': '$9.99', 'data-then': '$29', 'data-code': 'FOUNDINGCRISP'})[k], remove() {}};
  const doc = {
    readyState: 'complete',
    querySelector: () => mount,
    querySelectorAll: s => s === '[data-launch-price]' ? prices : s === '[data-sale-countdown]' ? countdowns : notes,
    createElement: () => ({style: {}, attachShadow: () => root}),
    body: {insertBefore() {}, hasAttribute: () => false}, documentElement: {style: {setProperty() {}}}
  };
  const win = {__kcNow: now, addEventListener() {}, setInterval() { return 1; }, clearInterval() {}};
  vm.runInNewContext(script, {window: win, document: doc, localStorage: {getItem: () => null}, Date});
  if (now < end) {
    const text = root.innerHTML.replace(/<[^>]+>/g, ' ');
    if (!text.includes('Black Friday sale: $9.99 once through December 2. Then $29.') || text.includes('FOUNDING') || /button class="copy"/.test(root.innerHTML)) throw Error(text);
    if (prices[0].textContent !== '$9.99') throw Error('early price reset');
    if (countdowns[0].hidden || countdowns[0].textContent !== 'Sale ends in 1 minute') throw Error('countdown missing');
  } else {
    if (root.innerHTML || prices[0].textContent !== '$29' || notes[0].style.display !== 'none') throw Error('expiry failed');
    if (!countdowns[0].hidden) throw Error('expired countdown still visible');
  }
  // German pages do not load founding.js; they carry their own price and note switch.
  const germanPrice = {textContent: '9,99 $', getAttribute: k => k === 'data-full-price' ? '29 $' : new Date(end).toISOString()};
  const germanNote = {removed: false, getAttribute: () => new Date(end).toISOString(), remove() {this.removed = true;}};
  vm.runInNewContext(german, {Date: {now: () => now, parse: Date.parse}, document: {
    querySelectorAll: s => s === '[data-price-ends]' ? [germanPrice] : [germanNote]
  }});
  if (germanPrice.textContent !== (now < end ? '9,99 $' : '29 $') || germanNote.removed !== (now >= end)) throw Error('German expiry failed');
  const crossSellPrices = xsell.map(p => ({textContent: p.text, getAttribute: k => p.attrs[k]}));
  vm.runInNewContext(xsellScript, {window:{addEventListener(){}},setTimeout(){},clearTimeout(){},Date: {now: () => now, parse: Date.parse}, document: {
    querySelectorAll: () => crossSellPrices.map(p => Object.assign(p, {hasAttribute: k => !!p.getAttribute(k)})),
    querySelector: () => null, documentElement: {classList:{remove(){}}}
  }});
  crossSellPrices.forEach((p, i) => {
    const expected = now < end ? xsell[i].text : xsell[i].attrs['data-regular-price'];
    if (p.textContent !== expected) throw Error('cross-sell expiry failed');
  });
}
// Use the prices and mounts from every shipped page, including bundle and cross-sell prices.
for (const surface of surfaces) for (const now of (active ? [end - 1, end, end + 1] : [end, end + 1])) {
  const prices = surface.prices.map(p => ({textContent: p.text, getAttribute: k =>
    k === 'data-full-price' ? p.full : new Date(end).toISOString()}));
  const root = {innerHTML: '', querySelector: () => ({addEventListener() {}})};
  const document = {
    readyState: 'complete', querySelector: () => ({getAttribute: k => surface.mount[k], remove() {}}),
    querySelectorAll: s => s === '[data-launch-price]' || s === '[data-price-ends]' ? prices : [],
    createElement: () => ({style: {}, attachShadow: () => root}),
    body: {insertBefore() {}, hasAttribute: k => k === 'data-no-sale-bar' && surface.noBar}, documentElement: {style: {setProperty() {}}}
  };
  if (surface.mount) vm.runInNewContext(script, {window: {__kcNow: now, addEventListener() {}, setInterval() { return 1; }, clearInterval() {}},
    document, localStorage: {getItem: () => null}, Date});
  else if (surface.localizedExpiry) vm.runInNewContext(german, {document, Date: {now: () => now, parse: Date.parse}});
  if (surface.noBar && root.innerHTML) throw Error(surface.name + ': sale bar should be disabled');
  prices.forEach((p, i) => {
    const expected = now < end ? surface.prices[i].text : surface.prices[i].full;
    if (p.textContent !== expected) throw Error(surface.name + ': expiry failed for ' + p.textContent);
  });
}
'''
    german = ''.join(re.findall(r'<script>(.*?)</script>', de_pages.PRICE_SCRIPT + de_pages.EXPIRY_SCRIPT))
    from gate_price_words import Document, normal
    with sale_clock.at(end):
        xsell_page = offer.render_html((llms_txt.SITE / 'thank-you/index.html').read_text(), sale_clock.now())
    cross_sell = [dict(text=normal(node.text()), attrs=node.attrs)
                  for node in Document(xsell_page).root.walk()
                  if 'data-regular-price' in node.attrs]
    assert [p['text'] for p in cross_sell] == [
        llms_txt.price_copy(thankyou_xsell.product_facts(slug, thankyou_xsell.FACTS))
        for _, slug, _ in thankyou_xsell.APPS]
    payload = {'script': (llms_txt.SITE / 'founding.js').read_text(),
               'german': german, 'xsellScript': re.search(r'<script data-crisp-offer>(.*?)</script>', xsell_page, re.S)[1],
               'xsell': cross_sell, 'end': int(end.timestamp() * 1000), 'surfaces': shipped_surfaces(shipped_active),
               'active': shipped_active}
    # A fixed Pacific date must survive the visitor's local time zone.
    import os
    for zone in ('America/Los_Angeles', 'Europe/Berlin', 'Asia/Tokyo'):
        subprocess.run(['node', '-e', probe], input=json.dumps(payload), text=True,
                       env=dict(os.environ, TZ=zone), check=True)
    print('launch prices: generator and JS boundary tests passed in three time zones; links and tracking unchanged')


if __name__ == '__main__':
    args = parse_args(__doc__).parse_args()
    with site_at(args.site.resolve(), args.today):
        main()
