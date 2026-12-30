#!/usr/bin/env python3
"""Check the shipped thank-you offers against the sale-bar master and base page."""

from html import unescape
from pathlib import Path
import re
import shutil
import subprocess

from gate_price_words import Document, without_code_discounts
import llms_txt
import offer
import picture_address
import sitewide_chrome
from test_price_boundaries_1220 import with_support_link
from test_bundle_sale_line import run_script

# RULES 101 and Astra 5f1d86a9 section 1, Dodo 20 Dec 04:36Z.
# Amount-only bundles and code-only sister offers omitted required terms.
SITE = Path(__file__).resolve().parent.parent
PAGE = "thank-you/index.html"
BASE = "6fc98ba96234e9fa9ac74399c00fd0b72079dae2"
PAGE_BASE = "b213e217"
BLOCK = re.compile(rb"(<!-- xsell:begin\b.*?<!-- xsell:end -->)", re.S)
LINK = re.compile(rb"<a\b[^>]*>.*?</a>", re.I | re.S)
TRACK = re.compile(rb'src="/track\.js\?v=[0-9a-f]{8}"')
BANNED = re.compile(
    r"%|\b(?:percent|save|saving|was|off|half|discount|regular\s+price|normally|hurry)\b"
    r"|\bonly\s+\d+\s+left\b|</?(?:s|del)\b|line-through|\.\s*\.", re.I
)

LIST = ("$39 once.", "$39 once.")  # Check Engine SEO, then Outlier, as the page lists them
HOLIDAY = ("Only $19.99 until December 24 at midnight Eastern.", "Only $16.99 until December 24 at midnight Eastern.")
NEW_YEAR = ("Only $19.99 until January 31 at midnight Eastern.", "Only $16.99 until January 31 at midnight Eastern.")
CASES = {
    "2026-12-06T08:16:43Z": LIST,
    "2026-12-06T08:16:44Z": HOLIDAY,
    "2026-12-06T09:00:00Z": HOLIDAY,
    "2026-12-25T04:59:58Z": HOLIDAY,
    "2026-12-25T04:59:58.999Z": HOLIDAY,
    "2026-12-25T04:59:59Z": LIST,
    "2026-12-25T04:59:59.999Z": LIST,
    "2026-12-25T05:00:00Z": NEW_YEAR,
    "2027-01-01T04:59:59Z": NEW_YEAR,
    "2027-01-01T04:59:59.999Z": NEW_YEAR,
    "2027-01-01T05:00:00Z": NEW_YEAR,
    "2027-02-01T04:59:58Z": NEW_YEAR,
    "2027-02-01T04:59:58.999Z": NEW_YEAR,
    "2027-02-01T04:59:59Z": NEW_YEAR,
    "2027-02-01T04:59:59.999Z": NEW_YEAR,
    "2027-02-01T05:00:00Z": LIST,
}

def offers(root, expected=LIST):
    rows = []
    for row in root.walk():
        if row.tag != "li":
            continue
        price, = (node for node in row.walk() if node.tag == "span")
        want = expected[len(rows)]
        assert price.text() == want, f"incorrect no-JavaScript price: {price.text()!r}"
        before, after = row.text().split(want)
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
    # The nav Download link goes to the clean download page since 2026-12-21; the pinned copy loses only that query.
    base = with_support_link(sitewide_chrome.NAV_QUERY.sub(r"\1\2", base.decode())).encode()
    assert LINK.findall(source) == LINK.findall(base), "thank-you links changed"
    before, block, after = BLOCK.split(source)
    before, after = (TRACK.sub(b'src="/track.js"', part) for part in (before, after))
    base_before, base_block, _ = BLOCK.split(base)
    shipped = subprocess.check_output(["git", "show", f"{PAGE_BASE}:{PAGE}"], cwd=SITE)
    shipped = with_support_link(sitewide_chrome.NAV_QUERY.sub(r"\1\2", shipped.decode())).encode()
    base_before, _, base_after = (TRACK.sub(b'src="/track.js"', part) if i != 1 else part
                                  for i, part in enumerate(BLOCK.split(shipped)))
    base_before = re.sub(rb"og\.png\?v=\d{8}(?!\d)", picture_address.address("og.png").encode(), base_before)
    # f838c652, bdf5b56c: both Pro restore modes on Mac, including after purchase.
    assert base_after.count(b"</main>") == 1
    base_after = base_after.replace(b"</main>", b'<p class="wrap">On Mac, Pro includes Photo Max and Video Max.</p></main>')
    # A payment still being checked (3-D Secure, a bank that takes a minute) is not a failed one.
    old_status = b"  var failed = status && status !== 'succeeded';\n"
    assert base_after.count(old_status) == 1
    base_after = base_after.replace(old_status, b"""  var failed = /^(failed|cancelled|canceled|requires_payment_method)$/.test(status);
  if (status && !failed && status !== 'succeeded') {
    document.getElementById('eyebrow').textContent = 'Payment processing';
    document.getElementById('headline').textContent = 'Your payment is being processed.';
  }
""")
    price = llms_txt.facts()["price"]
    # What a purchase counts for when the hub can't name the amount: the sale's price until it ends, then the list price (30 December 2026).
    end = offer.WINDOWS[-1][1]
    for old, new, times in ((b"purchase(19);", b"purchase(price);", 3), (b"amt <= 19 ? amt : 19)", f"amt <= {price} ? amt : price)".encode(), 1),
                            (b"var fired = false;", f"var fired = false, price = Date.now() < {end} ? {offer.amount(end - 1)} : {price};".encode(), 1)):
        assert base_after.count(old) == times, old
        base_after = base_after.replace(old, new)
    assert tuple(offer.mask(part.decode()) for part in (before,after)) == tuple(offer.mask(part.decode()) for part in (base_before,base_after)), "page changed outside the offer block"

    html = block.decode("utf-8")
    check_copy(unescape(html))
    assert "data-until" not in html, "old expiry markup is still present"
    assert "sale-bar.js" not in source.decode()
    base_offers = offers(Document(base_block.decode()).root)
    for time, rendered in run_script(source.decode(), CASES):
        _, markup, _ = BLOCK.split(rendered.encode())
        rows = offers(Document(markup.decode()).root, CASES[time])
        for row, original, want in zip(rows, base_offers, CASES[time]):
            actual = row["before"] + row["text"] + row["after"]
            assert actual == original["before"] + want + original["after"], (time,actual)
            check_copy(actual)
    print("Thank-you sale lines passed all date, copy, master table, and link checks")


if __name__ == "__main__":
    main()
