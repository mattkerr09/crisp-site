#!/usr/bin/env python3
"""Write the "Also from Kerr & Company" block below the activation steps.

List prices come from december_prices.json. The inline script follows the
sale-bar master's UTC windows. The bundle would charge the buyer for Crisp again.

    python3 site/_tools/thankyou_xsell.py
    python3 site/_tools/thankyou_xsell.py --check
"""
from __future__ import annotations

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    from _writer_args import flags

    _args = flags("--check")

HERE = Path(__file__).resolve().parent
SITE = HERE.parent
sys.path.insert(0, str(HERE))
import landing_pages  # noqa: E402

FACTS = HERE / "december_prices.json"
HUB = "https://kerr-affiliate-hub.kerrco.workers.dev/buy"
APPS = [("Check Engine SEO", "docket", "Audits your whole website on your own computer and tells you what to fix first."),
        ("Outlier", "outlier", "Runs AI models on your Mac with no cloud and no subscription.")]
# test_launch_prices imports this script under its original name.
EXPIRY_SCRIPT = """<script>
(function () {
  var SALES = [
    { name: "Holiday sale", code: "HOLIDAY", bp: 5000,
      starts: 1796545004000, ends: 1798779599000,
      endsText: "December 31 at midnight Eastern" },
    { name: "New Year sale", code: "NEWYEAR", bp: 3300,
      starts: 1798779600000, ends: 1801457999000,
      endsText: "January 31 at midnight Eastern" }
  ];
  var now = Date.now();
  var sale = SALES.find(function (entry) { return now >= entry.starts && now <= entry.ends; });
  if (!sale) return;
  document.querySelectorAll('[data-xsell-cents]').forEach(function (price) {
    var cents = Number(price.getAttribute('data-xsell-cents'));
    var total = cents - Math.round(cents * sale.bp / 10000);
    price.textContent = sale.name + ': $' + (total / 100).toFixed(2) + ' with code ' + sale.code +
      ', applied at checkout. Ends ' + sale.endsText + '.';
  });
})();
</script>"""


def money(d: Decimal) -> str:
    return f"${d:.2f}".replace(".00", "")


def list_price(name: str) -> Decimal:
    for p in json.loads(FACTS.read_text())["products"].values():
        if p["name"].startswith(name):
            if p.get("source") == "PRICE_USD":
                landing_pages.prepare_facts()
                return landing_pages.llms_txt.facts()["price"]
            return Decimal(p["price_cents"]) / 100
    raise SystemExit(f"no product named {name!r} in {FACTS}")


def sale_price(name: str) -> Decimal:
    for p in json.loads(FACTS.read_text())["products"].values():
        if p["name"].startswith(name):
            return Decimal(p["sale_price_cents"]) / 100
    raise SystemExit(f"no sale price for {name!r} in {FACTS}")


def product_facts(slug: str, path: Path = FACTS) -> dict:
    record = json.loads(path.read_text())
    product = record["products"][slug]
    return {"price": Decimal(product["price_cents"]) / 100,
            "now": Decimal(product["sale_price_cents"]) / 100, "ends": record["sale"]["ends"]}


def block() -> str:
    rows = []
    for name, slug, line in APPS:
        full = product_facts(slug, FACTS)["price"]
        copy = f"{money(full)} once."
        rows.append(
            f'    <li><strong>{name}.</strong> {line} '
            f'<span data-xsell-cents="{int(full * 100)}" data-product="{slug}" data-regular-price="{copy}">{copy}</span> '
            f'<a href="{HUB}/{slug}?src=ty-crisp-xsell" rel="nofollow" data-track="ty-xsell-{slug}">See {name}</a></li>')
    return "\n".join([
        "<!-- xsell:begin (written by _tools/thankyou_xsell.py) -->",
        '  <h2 style="margin-top:2.4rem">Also from Kerr &amp; Company</h2>',
        '  <ul class="lede" style="padding-left:1.2rem;text-align:left">', *rows, "  </ul>",
        "  " + EXPIRY_SCRIPT,
        "<!-- xsell:end -->"])


def main(check: bool = False) -> int:
    p = SITE / "thank-you" / "index.html"
    source = p.read_bytes().decode("utf-8")
    s = source
    if "<!-- xsell:begin" in s:
        s, replaced = re.subn(r"<!-- xsell:begin.*?<!-- xsell:end -->", lambda m: block(), s, flags=re.S)
        assert replaced == 1, "expected one marked cross-sell block"
    else:
        anchor = '  <p style="margin-top:2.6rem"><a class="btn" href="/#download">Download Crisp</a>'
        assert s.count(anchor) == 1, "the thank-you page's last block moved"
        s = s.replace(anchor, block() + "\n\n" + anchor)
    if check:
        if s != source:
            print(f"Cross-sell block in {p.relative_to(SITE)} needs regeneration")
            return 1
        print(f"Cross-sell block in {p.relative_to(SITE)} matches the generator")
        return 0
    p.write_bytes(s.encode("utf-8"))
    print(f"wrote the cross-sell into {p.relative_to(SITE)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(_args.check))
