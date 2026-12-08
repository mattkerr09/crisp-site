#!/usr/bin/env python3
"""Check the two English bundle lines against the sale bar and base pages."""

from html import unescape
import json
from pathlib import Path
import re
import shutil
import subprocess

from gate_price_words import Document, without_code_discounts
import llms_txt
from page_dates import content_changed
from test_first_party_links_1207 import BUY, DOWNLOAD, HUB, ORIGIN


SITE = Path(__file__).resolve().parents[1]
BASE = "f84a835ebfca73ac41d489d4484b5ed3bf00f555"
MASTER = Path("/Users/matthewkerr/ops/kit/sale-bar/sale-bar.js")
PAGES = {"index.html": "crisp-home", "pricing/index.html": "crisp-pricing"}
LINK = re.compile(rb"<a\b[^>]*>.*?</a>|<link\b[^>]*>", re.I | re.S)
SCHEMA = re.compile(rb'<script\b[^>]*type="application/ld\+json"[^>]*>.*?</script>', re.I | re.S)
BANNED = re.compile(
    r"%|\b(?:percent|save|saving|was|off|half|discount|regular\s+price|normally|hurry)\b"
    r"|\bonly\s+\d+\s+left\b|</?(?:s|del)\b|line-through|\.\s*\.", re.I
)

LEAD = "All three apps, Crisp, Check Engine SEO and Outlier. "
LIST = "$79 once"
HOLIDAY = "50% off with code HOLIDAY, applied at checkout until December 31 at midnight Eastern"
NEW_YEAR = "33% off with code NEWYEAR, applied at checkout until January 31 at midnight Eastern"
SAME_CODE = "Same code, applied at checkout"
CASES = {
    "2026-12-06T08:16:43Z": LIST,
    "2026-12-06T08:16:44Z": HOLIDAY,
    "2026-12-06T09:00:00Z": HOLIDAY,
    "2027-01-01T04:59:59Z": HOLIDAY,
    "2027-01-01T04:59:59.001Z": LIST,
    "2027-01-01T05:00:00Z": NEW_YEAR,
    "2027-02-01T04:59:59Z": NEW_YEAR,
    "2027-02-01T04:59:59.001Z": LIST,
    "2027-02-01T05:00:00Z": LIST,
}

PROBE = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const {script, pageSales, masterSales, bundle, times, home} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

function readSales(table) {
  return JSON.parse(vm.runInNewContext(table + '\nJSON.stringify(SALES)', {}, {timeout: 1000}));
}
assert.deepEqual(readSales(pageSales), readSales(masterSales), 'sale table differs from the master');

const states = {};
for (const time of times) {
  let proNote;
  const card = {contains: el => el === proNote};
  const proPrice = {
    insertAdjacentElement(position, el) {
      assert.equal(position, 'afterend');
      proNote = el;
      return el;
    }
  };
  const price = {
    textContent: bundle.price,
    closest(selector) {
      assert.equal(selector, '.tier.pro');
      return home ? card : null;
    },
    set innerHTML(_) { throw new Error('bundle price must use textContent'); }
  };
  let ready;
  const document = {
    querySelector(selector) {
      if (selector === '.tier.pro .price') return home ? proPrice : null;
      if (selector === '.pbox-price') return home ? null : proPrice;
      if (selector === '.tier.pro .price-change' || selector === '.pbox-change') return proNote || null;
      assert.match(selector, /^\[data-[\w-]+\]$/);
      return Object.hasOwn(bundle.attrs, selector.slice(1, -1)) ? price : null;
    },
    createElement(tag) {
      assert.equal(tag, 'p');
      return {setAttribute() {}};
    },
    addEventListener(event, callback) {
      assert.equal(event, 'DOMContentLoaded');
      assert.equal(ready, undefined);
      ready = callback;
    }
  };
  class Clock extends Date { static now() { return Date.parse(time); } }
  const context = vm.createContext({document, Date: Clock});
  vm.runInContext(script, context, {timeout: 1000});
  if (ready) vm.runInContext('ready()', Object.assign(context, {ready}), {timeout: 1000});
  states[time] = bundle.before + price.textContent + bundle.after;
}
process.stdout.write(JSON.stringify(states));
"""


def sales_table(source):
    match = re.search(r"\bvar SALES = \[.*?^[ \t]*\];", source, re.S | re.M)
    assert match, "missing SALES table"
    return match[0]


def links(source, tag):
    links = LINK.findall(source)
    index, = (i for i, link in enumerate(links) if tag in link.partition(b">")[0])
    opening, _, rest = links[index].partition(b">")
    inner = rest[:-len(b"</a>")]
    links[index] = opening + b">" + rest[len(inner):]
    return links, inner.decode("utf-8")


def check_copy(copy, path):
    match = BANNED.search(without_code_discounts(copy))
    assert not match, f"{path}: banned bundle copy or markup: {match[0]!r}"


def main():
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required to run the bundle sale line test")

    local = (SITE / "sale-bar.js").read_bytes()
    master = MASTER.read_bytes() if MASTER.is_file() else local
    assert local == master, "sale-bar.js differs from the master"
    master_sales = sales_table(master.decode("utf-8"))
    crisp_price = llms_txt.facts()["price"]
    price_copy = f"{llms_txt.money(crisp_price)} once.".encode()
    for path, src in PAGES.items():
        source = (SITE / path).read_bytes()
        base = subprocess.check_output(["git", "show", f"{BASE}:{path}"], cwd=SITE)
        # Refresh the Crisp price fields in the snapshot before comparing exact markup.
        base = (base.replace(b"$19 once through January 31. Then $29.", price_copy)
                .replace(b"$19 once.", price_copy)
                .replace(b'"price": "19.00"', f'"price": "{crisp_price:.2f}"'.encode())
                .replace(b'"validFrom": "2026-12-04"', f'"validFrom": "{llms_txt.PRICE_FROM}"'.encode()))
        if b'"dateModified":"2026-12-04"' in base:
            modified = content_changed(SITE / path)
            base = base.replace(b'"dateModified":"2026-12-04"', f'"dateModified":"{modified}"'.encode())
        tag = f'/buy/bundle?src={src}"'.encode("utf-8")
        current_links, inner = links(source, tag)
        base_links, base_inner = links(base, tag)
        for route in (BUY, DOWNLOAD):
            old = f'href="{HUB}{route}?'.encode()
            new = f'href="{ORIGIN}{route}?'.encode()
            base_links = [link.replace(old, new) for link in base_links]
        if path == "index.html":
            for i, link in enumerate(base_links):
                if b'data-track="hero"' in link.partition(b">")[0]:
                    base_links[i] = link.replace(b"Download free for Mac", b"Download for Mac")
                if b'data-track="hero-windows"' in link.partition(b">")[0]:
                    base_links[i] = link.replace(b"Download free for Windows", b"Download for Windows")
        assert current_links == base_links, f"{path}: link markup changed"
        assert SCHEMA.findall(source) == SCHEMA.findall(base), f"{path}: JSON-LD changed"
        check_copy(unescape(inner), path)

        bundle = Document(inner).root
        before, price, after = bundle.children
        assert price.tag == "span" and price.attrs == {"data-bundle-price": None}, path
        assert bundle.text() == Document(base_inner).root.text() == LEAD + LIST + ".", path
        assert (before, price.text(), after) == (LEAD, LIST, "."), path

        page_script, = (element for element in Document(source.decode("utf-8")).root.walk()
                        if element.tag == "script" and "data-bundle-sale" in element.attrs)
        assert page_script.attrs == {"data-bundle-sale": None}, path
        script = page_script.text()
        payload = dict(script=script, pageSales=sales_table(script), masterSales=master_sales,
                       bundle=dict(before=before, price=price.text(), after=after, attrs=price.attrs),
                       times=list(CASES), home=path == "index.html")
        result = subprocess.run([node, "-e", PROBE], input=json.dumps(payload), text=True,
                                stdout=subprocess.PIPE, check=True)
        states = json.loads(result.stdout)
        for time, expected_price in CASES.items():
            if path == "index.html" and expected_price != LIST:
                expected_price = SAME_CODE
            expected = LEAD + expected_price + "."
            assert states[time] == expected, f"{path} at {time}: got {states[time]!r}, expected {expected!r}"
            check_copy(states[time], path)
    print("Bundle sale lines passed for both pages at all sale boundaries. Links and JSON-LD match the expected markup.")


if __name__ == "__main__":
    main()
