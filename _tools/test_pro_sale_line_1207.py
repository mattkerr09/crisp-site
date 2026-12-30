#!/usr/bin/env python3
"""Check the generated Pro sale line and the download box that reads it."""

import json
import re
import shutil
import subprocess

import llms_txt
import offer
import sale_clock
from gate_price_words import Document
SITE = offer.SITE
HOLIDAY = "Only $9.99 until December 24"
NEW_YEAR = "Only $9.99 until January 31"


CASES = {
    "2026-12-06T08:16:43Z": "",
    "2026-12-10T12:00:00Z": HOLIDAY + ". Then $29.99.",
    "2026-12-25T04:59:58Z": HOLIDAY + ". Then $29.99.",
    "2026-12-25T04:59:58.999Z": HOLIDAY + ". Then $29.99.",
    "2026-12-25T04:59:59Z": "",
    "2026-12-25T04:59:59.999Z": "",
    "2026-12-25T05:00:00Z": NEW_YEAR + ". Then $29.99.",
    "2027-01-01T04:59:59.999Z": NEW_YEAR + ". Then $29.99.",
    "2027-01-01T05:00:00Z": NEW_YEAR + ". Then $29.99.",
    "2027-02-01T04:59:58Z": NEW_YEAR + ". Then $29.99.",
    "2027-02-01T04:59:58.999Z": NEW_YEAR + ". Then $29.99.",
    "2027-02-01T04:59:59Z": NEW_YEAR + ". Then $29.99.",
    "2027-02-01T04:59:59.999Z": NEW_YEAR + ". Then $29.99.",
    "2027-01-15T12:00:00Z": NEW_YEAR + ". Then $29.99.",
    "2027-02-01T05:00:00Z": "",
}

PROBE = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {pages, track, cases, listPrice} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

class Element {
  constructor(tag, text = '') {
    this.tag = tag;
    this.text = text;
    this.children = [];
    this.attrs = {};
  }
  set textContent(text) { this.text = text; }
  get textContent() { return this.text + this.children.map(child => child.textContent).join(''); }
  setAttribute(name, value) { this.attrs[name] = value; }
  appendChild(child) { this.children.push(child); }
}

for (const {path, script, nodes, amountIndex, noteIndex, checkout, amountSelector, noteSelector} of pages) {
  for (const [time, expected] of Object.entries(cases)) {
    const state = require('./sale-bar.js').state(Date.parse(time), 'crisp');
    const expectedPrice = state ? state.price : listPrice;
    const where = path + ' at ' + time;
    const elements = nodes.map(([textContent,bar,saleOffer])=>({textContent,saleOffer,hasAttribute:k=>k==='data-sale-bar'&&bar}));
    let box;
    const download = {parentNode: {insertBefore: el => { box = el; }}};
    const document = {
      documentElement: {lang: 'en', classList: {contains: () => false,remove(){}}},
      head: new Element('head'),
      getElementById: () => null,
      createElement: tag => new Element(tag),
      querySelectorAll: selector => selector === '[data-sale-countdown]' ? [] : selector === '[data-sale-offer]' ? elements.filter(el => el.saleOffer) : elements,
      querySelector(selector) {
        if (selector === amountSelector) return elements[amountIndex];
        if (selector === noteSelector) return elements[noteIndex];
        if (selector === 'a[href*="//crispvideo.app/buy/crisp"]') return {href: checkout};
        return null;
      }
    };
    class Clock extends Date { static now() { return Date.parse(time); } }
    const context = vm.createContext({document, Date: Clock, URL, download, window:{addEventListener(){}},
      setTimeout(){},clearTimeout(){}});
    vm.runInContext(script, context, {timeout: 1000});
    assert.equal(elements[amountIndex].textContent, expectedPrice, where);
    assert.equal(elements[noteIndex].textContent, expected, where);
    assert.equal(elements[noteIndex].hidden, !expected, where);
    vm.runInContext(track + '\ncrispNextSteps(download, false)', context, {timeout: 1000});
    const pro = box.children.find(el => el.className === 'crisp-next-pro');
    const buy = box.children.find(el => el.className === 'crisp-next-buy');
    const words = elements.filter(el => el.saleOffer && !el.hidden && el.textContent.trim());
    const note = elements[noteIndex];
    let proSaid = '';
    if (expected) {
      const said = words.length ? words[0].textContent.replace(/\s+/g, ' ').replace(/^[\s,]+/, '').trim()
        : note.textContent.replace(/\. Then \$[\d.]+\.$/, '').replace(/^Only /, 'only ');  // the button and this note keep the sale alone, not the price after it
      assert.equal(buy.textContent, 'Buy Crisp Pro, ' + said, where);
      proSaid = said;
      assert(buy.textContent.includes(expectedPrice) && /^Buy Crisp Pro, only \$/.test(buy.textContent), where + ': ' + buy.textContent);
    } else {
      assert.equal(words.length, 0, where + ': sale words outside a sale');
      assert.equal(buy.textContent, 'Buy Crisp Pro, ' + expectedPrice + ' once', where);
    }
    assert.equal(pro.textContent, 'Free exports carry a small mark. Pro removes it' + (proSaid ? ': ' + proSaid : '') + '.', where);
    assert(/^https:\/\/crispvideo\.app\/buy\/crisp\?src=(?:home|pricing|download|page)-after-download$/.test(buy.href), where + ': ' + buy.href);
  }
}
"""


def page(path, price_selector, amount_selector, note_selector):
    source = (SITE / path).read_text(encoding="utf-8")
    assert '<script data-crisp-offer>' in source, f'{path}: missing inline offer'
    assert any(offer.render_html(source, t) == source for t in offer.TIMES), f'{path}: stale static price or note'
    script, = re.findall(r'<script data-crisp-offer>(.*?)</script>', source, re.S)
    markers = list(offer.MARK.finditer(source))
    nodes = [(m[4], m[3] == "sale-bar", m[3] == "sale-offer") for m in markers]
    note_index, = (i for i, m in enumerate(markers) if m[3] == "crisp-offer-line")
    amount_index = note_index - 1
    for instant, expected in CASES.items():
        with sale_clock.at(sale_clock.parse(instant)):
            page = offer.render_html(source, sale_clock.now())
            root = Document(page).root
            price_class = price_selector.split(".")[-1]
            price, = (el for el in root.walk() if price_class in el.attrs.get("class", "").split()
                      and any("data-launch-price" in child.attrs for child in el.walk()))
            amount, = (el.text() for el in price.walk() if "data-launch-price" in el.attrs)
            note, = (el for el in root.walk() if "data-crisp-offer-line" in el.attrs)
            assert price.text() == amount + " once" and amount == offer.money(offer.amount(sale_clock.now()))
            assert note.tag == "p" and note.attrs["class"] == note_selector.split(".")[-1]
            assert note.text() == expected and ("hidden" in note.attrs) == (not expected)
            assert re.search(r'</span> (?:<small>once</small></div>|once</p>)(?:<div data-sale-countdown hidden [^>]*></div>)?<p class="' +
                             re.escape(note.attrs["class"]) + '" data-crisp-offer-line', page), path
    checkout = next(el.attrs["href"] for el in root.walk()
                    if "//crispvideo.app/buy/crisp" in el.attrs.get("href", ""))
    return dict(path=path, script=script, nodes=nodes, amountIndex=amount_index, noteIndex=note_index,
                checkout=checkout, amountSelector=amount_selector, noteSelector=note_selector)


def main():
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required to run the Pro sale line test")
    source = (SITE / "track.js").read_text(encoding="utf-8")
    match = re.search(r"/\* next-steps:begin \*/(.*?)/\* next-steps:end \*/", source, re.S)
    assert match, "missing next-steps block"
    pages = [
        page("index.html", ".tier.pro .price", ".tier.pro .price [data-launch-price]", ".tier.pro .price-change"),
        page("pricing/index.html", ".pbox-price", ".pbox-amt[data-launch-price]", ".pbox-change"),
        page("download/index.html", ".pbox-price", ".pbox-amt[data-launch-price]", ".pbox-change"),
        page("w/index.html", ".pbox-price", ".pbox-amt[data-launch-price]", ".pbox-change"),
        page("restored/index.html", ".pbox-price", ".pbox-amt[data-launch-price]", ".pbox-change"),
    ]
    payload = dict(pages=pages, track=match[1], cases=CASES, listPrice=llms_txt.money(llms_txt.facts()["price"]))
    result = subprocess.run([node, "-e", PROBE], input=json.dumps(payload), text=True, cwd=SITE)
    if result.returncode:
        return 1
    print(f"Pro sale lines and download boxes passed for {len(pages)} pages at all sale instants.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
