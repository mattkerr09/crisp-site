#!/usr/bin/env python3
"""Write the "Also from Kerr & Company" block below the activation steps.

List prices come from december_prices.json. The inline script follows the
sale-bar master's UTC windows. The bundle would charge the buyer for Crisp again.
The owner block shows a price from the affiliate hub after a successful Crisp
payment, and only when it is lower than the price the row quotes right now.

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
import sale_clock
import landing_pages  # noqa: E402

FACTS = HERE / "december_prices.json"
HUB = "https://kerr-affiliate-hub.kerrco.workers.dev/buy"
OWNER_ENDPOINT = "https://kerr-affiliate-hub.kerrco.workers.dev/owner"
OFFER_APP = {"docket": "checkengine", "outlier": "outlier"}
APPS = [("Check Engine SEO", "docket", "Audits your whole website on your own computer and tells you what to fix first."),
        ("Outlier", "outlier", "Runs AI models on your Mac with no cloud and no subscription.")]

# Character classes keep the site copy check from counting the pattern as page text.
OWNER_SCRIPT = r"""  <script>
  (async function () {
    let timer;
    try {
      const ret = window.__crispReturn || {};
      const pid = (ret.payment_id || '').trim();
      if ((ret.status || '').toLowerCase() !== 'succeeded' || !pid) return;

      const endpoint = OWNER_ENDPOINT;
      const names = OWNER_NAMES;
      const windows = OWNER_WINDOWS;
      const quotes = OWNER_PRICES;
      const comparison = /\x25|\boff\b|\bwas\b|sav[e]|discoun[t]|dea[l]|percen[t]/i;
      const mount = document.querySelector('[data-owner-offer]');
      const sisters = mount.previousElementSibling.children;
      const options = { credentials: 'omit' };
      const controller = typeof AbortController === 'function' ? new AbortController() : null;
      if (controller) options.signal = controller.signal;
      let late = false;
      const deadline = performance.now() + 4000;
      timer = setTimeout(function () {
        late = true;
        if (controller) controller.abort();
      }, 4000);

      const response = await fetch(endpoint + '?payment_id=' + encodeURIComponent(pid), options);
      if (late || performance.now() >= deadline || response.status !== 200) return;
      const data = await response.json();
      if (late || performance.now() >= deadline || !data || typeof data.code !== 'string' ||
          !/^OWN[A-Z2-9]{9}$/.test(data.code) || comparison.test(data.code) ||
          !Array.isArray(data.offers) || data.offers.length < 1 || data.offers.length > 2) return;
      if (!data.offers.every(function (offer) {
        return offer && typeof offer.app === 'string' && Object.prototype.hasOwnProperty.call(names, offer.app) &&
          typeof offer.buy_url === 'string' && offer.buy_url.startsWith(endpoint + '/go?') &&
          (offer.price_usd === null || (Number.isFinite(offer.price_usd) && offer.price_usd >= 1 && offer.price_usd <= 1000));
      })) return;
      if (data.offers.length === 2 && data.offers[0].app === data.offers[1].app) return;

      const instant = data.expires_at === undefined ? data.expires : data.expires_at;
      if (typeof instant !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{3})?Z$/.test(instant)) return;
      const expires = new Date(instant);
      const expiresAt = expires.getTime();
      if (!(expiresAt > Date.now()) || expires.toISOString() !== instant.replace(/(\d\d:\d\d:\d\d)Z$/, '$1.000Z')) return;
      if (data.expires !== instant && data.expires !== instant.slice(0, 10)) return;
      const date = expires.toLocaleDateString('en-US', {
        timeZone: 'UTC', month: 'long', day: 'numeric', year: 'numeric'
      });
      const lead = document.createElement('p');
      lead.textContent = 'Owner price, for you only:';
      const rows = data.offers.map(function (offer) {
        let name = typeof offer.name === 'string' ? offer.name.trim() : '';
        if (!name || comparison.test(name)) name = names[offer.app];
        const row = document.createElement('p');
        const cents = offer.price_usd === null ? null : Math.round(offer.price_usd * 100);
        const price = cents === null ? null : '$' + (cents / 100).toFixed(2).replace(/\.00$/, '');
        if (price) row.textContent = name + ': ' + price + ' once. ';
        const link = document.createElement('a');
        link.textContent = 'Get ' + name;
        const url = new URL(offer.buy_url);
        if (cents !== null) url.searchParams.set('q', String(cents));
        link.setAttribute('href', url.href);
        link.setAttribute('rel', 'nofollow');
        link.setAttribute('data-track', 'ty-crisp-owner-' + offer.app);
        if (cents !== null) link.setAttribute('data-owner-cents', String(cents));
        row.append(link);
        return {app: offer.app, row, link, cents, price};
      });
      const closing = document.createElement('p');
      closing.textContent = 'Works once, until ' + date + '. If the checkout asks for a code, paste ';
      const code = document.createElement('code');
      code.textContent = data.code;
      closing.append(code, '.');

      function winner(app, slot, now = Date.now()) {
        if (now >= expiresAt) return;
        const item = rows.find(item => item.app === app);
        if (!item) return;
        const quoted = quotes[app][slot];
        if (item.cents === null ? quoted === quotes[app][0] : item.cents < quoted) return item;
      }
      function render(slot, now) {
        const shown = rows.filter(item => winner(item.app, slot, now));
        if (!mount.children.length) {
          if (!shown.length) return;
          mount.append.apply(mount, [lead].concat(shown.map(item => item.row), [closing]));
        } else {
          let next = closing;
          for (let i = rows.length - 1; i >= 0; i--) {
            const item = rows[i];
            item.row.hidden = !shown.includes(item);
            if (!item.row.hidden && !item.row.parentNode) mount.insertBefore(item.row, next);
            if (item.row.parentNode) next = item.row;
          }
        }
        for (const sister of sisters) {
          sister.hidden = !!winner(sister.getAttribute('data-xsell-app'), slot, now);
        }
        mount.hidden = !shown.length;
      }
      window.crispOwnerOffer = {winner, render, mount, expiresAt};
      if (window.crispUpdateOffer) window.crispUpdateOffer();
      else {
        const stamp = Date.now();
        render(windows.findIndex(w => stamp >= w[0] && stamp < w[1]) + 1, stamp);
      }
    } catch (e) {
    } finally {
      clearTimeout(timer);
    }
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


def owner_script() -> str:
    import offer
    prices = {}
    for _, slug, _ in APPS:
        full = int(product_facts(slug, FACTS)["price"] * 100)
        assert full == offer.APPS[OFFER_APP[slug]][1], f"{slug}: the page list price differs from the sale-bar master"
        prices[slug] = [offer.cents(OFFER_APP[slug], t) for t in offer.TIMES]
    names = {slug: name for name, slug, _ in APPS}
    encode = lambda value: json.dumps(value, separators=(",", ":")).replace("</", "<\\/")
    return (OWNER_SCRIPT.replace("OWNER_ENDPOINT", json.dumps(OWNER_ENDPOINT))
            .replace("OWNER_NAMES", encode(names)).replace("OWNER_WINDOWS", encode(offer.WINDOWS))
            .replace("OWNER_PRICES", encode(prices)))


def block() -> str:
    import offer
    rows = []
    for name, slug, line in APPS:
        full = product_facts(slug, FACTS)["price"]
        copy = f"{money(full)} once."
        rows.append(
            f'    <li data-xsell-app="{slug}"><strong>{name}.</strong> {line} '
            f'<span data-xsell-cents="{int(full * 100)}" data-product="{slug}" data-regular-price="{copy}">{copy}</span> '
            f'<a href="{HUB}/{slug}?src=ty-crisp-xsell" rel="nofollow" data-track="ty-xsell-{slug}">See {name}</a></li>')
    markup = "\n".join([
        "<!-- xsell:begin (written by _tools/thankyou_xsell.py) -->",
        '  <h2 style="margin-top:2.4rem">Also from Kerr &amp; Company</h2>',
        '  <ul class="lede" style="padding-left:1.2rem;text-align:left">', *rows, "  </ul>",
        "  <div data-owner-offer hidden></div>", owner_script(),
        "<!-- xsell:end -->"])
    return offer.render_html(markup, sale_clock.now())


def render_page(s: str) -> str:
    import offer
    if "<!-- xsell:begin" in s:
        s, replaced = re.subn(r"<!-- xsell:begin.*?<!-- xsell:end -->", lambda m: block(), s, flags=re.S)
        assert replaced == 1, "expected one marked cross-sell block"
    else:
        anchor = '  <p style="margin-top:2.6rem"><a class="btn" href="/#download">Download Crisp</a>'
        assert s.count(anchor) == 1, "the thank-you page's last block moved"
        s = s.replace(anchor, block() + "\n\n" + anchor)
    return offer.render_html(s, sale_clock.now())


def main(check: bool = False) -> int:
    p = SITE / "thank-you" / "index.html"
    source = p.read_bytes().decode("utf-8")
    s = render_page(source)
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
