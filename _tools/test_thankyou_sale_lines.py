#!/usr/bin/env python3
"""Check the shipped thank-you offers against the sale-bar master and base page."""

from html import unescape
import json
from pathlib import Path
import re
import shutil
import subprocess

from gate_price_words import Document, without_code_discounts
import llms_txt

SITE = Path(__file__).resolve().parent.parent
PAGE = "thank-you/index.html"
BASE = "6fc98ba96234e9fa9ac74399c00fd0b72079dae2"
MASTER = Path("/Users/matthewkerr/ops/kit/sale-bar/sale-bar.js")
BLOCK = re.compile(rb"(<!-- xsell:begin\b.*?<!-- xsell:end -->)", re.S)
LINK = re.compile(rb"<a\b[^>]*>.*?</a>", re.I | re.S)
BANNED = re.compile(
    r"%|\b(?:percent|save|saving|was|off|half|discount|regular\s+price|normally|hurry)\b"
    r"|\bonly\s+\d+\s+left\b|</?(?:s|del)\b|line-through|\.\s*\.", re.I
)

LIST = "$39 once."
HOLIDAY = "Holiday sale: 50% off with code HOLIDAY, applied at checkout. Ends December 31 at midnight Eastern."
NEW_YEAR = "New Year sale: 33% off with code NEWYEAR, applied at checkout. Ends January 31 at midnight Eastern."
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
const {script, pageSales, masterSales, offers, times} = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));

function readSales(table) {
  return JSON.parse(vm.runInNewContext(table + '\nJSON.stringify(SALES)', {}, {timeout: 1000}));
}
const sales = readSales(masterSales).map(({endsShort, ...sale}) => sale);
assert.deepEqual(readSales(pageSales), sales, 'sale table differs from the master');

const states = {};
for (const time of times) {
  const prices = offers.map(offer => ({
    textContent: offer.text,
    getAttribute: name => offer.attrs[name] ?? null,
    set innerHTML(_) { throw new Error('offer price must use textContent'); }
  }));
  const document = {
    querySelectorAll(selector) {
      assert.match(selector, /^\[data-[\w-]+\]$/);
      return prices.filter(price => price.getAttribute(selector.slice(1, -1)) !== null);
    }
  };
  class Clock extends Date { static now() { return Date.parse(time); } }
  vm.runInNewContext(script, {document, Date: Clock}, {timeout: 1000});
  states[time] = prices.map((price, i) => offers[i].before + price.textContent + offers[i].after);
}
process.stdout.write(JSON.stringify(states));
"""


def sales_table(source):
    match = re.search(r"\bvar SALES = \[.*?^[ \t]*\];", source, re.S | re.M)
    assert match, "missing SALES table"
    return match.group()


def offers(root):
    rows = []
    for row in root.walk():
        if row.tag != "li":
            continue
        price, = (node for node in row.walk() if node.tag == "span")
        assert price.text() == LIST, f"incorrect no-JavaScript price: {price.text()!r}"
        before, after = row.text().split(LIST)
        rows.append(dict(text=price.text(), attrs=price.attrs, before=before, after=after))
    assert len(rows) == 2, "expected two cross-sell offers"
    return rows


def check_copy(copy):
    match = BANNED.search(without_code_discounts(copy))
    assert not match, f"banned offer copy or markup: {match.group()!r}"


def main():
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node.js is required to run the thank-you sale script test")

    source = (SITE / PAGE).read_bytes()
    base = subprocess.check_output(["git", "show", f"{BASE}:{PAGE}"], cwd=SITE)
    assert LINK.findall(source) == LINK.findall(base), "thank-you links changed"
    before, block, after = BLOCK.split(source)
    base_before, base_block, base_after = BLOCK.split(base)
    base_before = base_before.replace(b"og.png?v=20261204", b"og.png?v=20261206")
    price = llms_txt.facts()["price"]
    base_after = (base_after.replace(b"purchase(19)", f"purchase({price})".encode())
                  .replace(b"amt <= 19 ? amt : 19);   ", f"amt <= {price} ? amt : {price});".encode()))
    assert (before, after) == (base_before, base_after), "page changed outside the offer block"

    html = block.decode("utf-8")
    expression = ("  var pct = Math.round(sale.bp / 100) + '%';\n"
                  "  var copy = sale.name + ': ' + pct + ' off with code ' + sale.code +\n")
    check_copy(unescape(html).replace(expression, "", 1))
    assert "data-until" not in html, "old expiry markup is still present"
    root = Document(html).root
    script, = (element for element in root.walk() if element.tag == "script")
    assert not script.attrs, "expected a plain inline sale script"
    script = script.text()
    current_offers = offers(root)
    base_offers = offers(Document(base_block.decode("utf-8")).root)
    payload = dict(script=script, pageSales=sales_table(script),
                   masterSales=sales_table(MASTER.read_text(encoding="utf-8")),
                   offers=current_offers, times=list(CASES))
    result = subprocess.run([node, "-e", PROBE], input=json.dumps(payload), text=True,
                            stdout=subprocess.PIPE, check=True)
    states = json.loads(result.stdout)
    for time, price in CASES.items():
        expected = [offer["before"] + price + offer["after"] for offer in base_offers]
        assert states[time] == expected, f"{time}: got {states[time]!r}, expected {expected!r}"
        for line in states[time]:
            check_copy(line)
    print("Thank-you sale lines passed all date, copy, master table, and link checks")


if __name__ == "__main__":
    main()
